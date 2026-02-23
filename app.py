from flask import Flask, request, jsonify, send_from_directory
import sqlite3
import datetime
import os
import cv2
import numpy as np
from werkzeug.utils import secure_filename

# YOLO só será importado se o modelo existir
try:
    from ultralytics import YOLO
    YOLO_AVAILABLE = True
except ImportError:
    YOLO_AVAILABLE = False

UPLOAD_FOLDER = 'uploads'
RESULTS_FOLDER = 'results'
DB_FOLDER = 'db'
DB_PATH = os.path.join(DB_FOLDER, 'lixo_detectado.db')
MODEL_PATH = 'best.pt'
YOLO_MODEL_PATH = 'yolov8n.pt'
WEB_FOLDER = 'web'
# Configuráveis
# Se setar para None ou ['*'] aceita qualquer classe detectada.
DETECT_CLASSES = None
# Para depuração, exporte KEEP_UPLOADS_FOR_DEBUG=1 no ambiente para NÃO remover uploads sem detecção
KEEP_UPLOADS_FOR_DEBUG = os.environ.get('KEEP_UPLOADS_FOR_DEBUG') == '1'

app = Flask(__name__)

# Garante que as pastas existem
os.makedirs(UPLOAD_FOLDER, exist_ok=True)
os.makedirs(RESULTS_FOLDER, exist_ok=True)
os.makedirs(DB_FOLDER, exist_ok=True)

# VERIFICA E ATUALIZA A ESTRUTURA DO BANCO DE DADOS
with sqlite3.connect(DB_PATH) as conn:
    # Verifica se a tabela existe
    cur = conn.cursor()
    cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='lixo_detectado'")
    table_exists = cur.fetchone()
    
    if table_exists:
        # Verifica se as colunas novas existem
        try:
            cur.execute("SELECT detected_image_path, people_removed FROM lixo_detectado LIMIT 1")
        except sqlite3.OperationalError:
            # Adiciona as colunas faltantes
            print("Adicionando colunas faltantes ao banco de dados...")
            conn.execute('ALTER TABLE lixo_detectado ADD COLUMN detected_image_path TEXT')
            conn.execute('ALTER TABLE lixo_detectado ADD COLUMN people_removed INTEGER DEFAULT 0')
    
    # Cria a tabela se não existir (com estrutura completa)
    conn.execute('''
        CREATE TABLE IF NOT EXISTS lixo_detectado (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            image_path TEXT,
            detected_image_path TEXT,
            device_id TEXT,
            latitude REAL,
            longitude REAL,
            class_id INTEGER,
            class_name TEXT,
            confidence REAL,
            x1 REAL, y1 REAL, x2 REAL, y2 REAL,
            timestamp TEXT,
            people_removed INTEGER DEFAULT 0
        )
    ''')

# Carrega os modelos YOLO se disponíveis
model_lixo = None
model_pessoas = None

if YOLO_AVAILABLE:
    if os.path.exists(MODEL_PATH):
        try:
            model_lixo = YOLO(MODEL_PATH)
            print(f"Modelo de lixo carregado: {MODEL_PATH}")
        except Exception as e:
            print(f"Erro ao carregar modelo de lixo: {e}")
    
    try:
        if os.path.exists(YOLO_MODEL_PATH):
            model_pessoas = YOLO(YOLO_MODEL_PATH)
            print("Modelo YOLO padrão (pessoas) carregado")
        else:
            # tenta carregar modelo padrão da ultralytics (pode baixar automaticamente)
            model_pessoas = YOLO('yolov8n.pt')
            print("Modelo YOLO padrão (pessoas) carregado (remote)")
    except Exception as e:
        model_pessoas = None
        print(f"Não foi possível carregar o modelo de pessoas: {e}")

# Função para remover pessoas da imagem
def remover_pessoas(image):
    if model_pessoas is None:
        return image, 0

    try:
        results = model_pessoas(image, classes=[0])  # classe 0 = 'person'
    except Exception:
        return image, 0

    people_count = 0
    image_sem_pessoas = image.copy()

    for r in results:
        for box in r.boxes:
            try:
                if int(box.cls[0]) == 0:  # Person
                    people_count += 1
                    x1, y1, x2, y2 = map(int, box.xyxy[0])
                    cv2.rectangle(image_sem_pessoas, (x1, y1), (x2, y2), (0, 0, 0), -1)
            except Exception:
                continue

    return image_sem_pessoas, people_count

# Rotas para servir o frontend
@app.route('/')
def index():
    return send_from_directory(WEB_FOLDER, 'index.html')

@app.route('/<path:filename>')
def static_files(filename):
    return send_from_directory(WEB_FOLDER, filename)

@app.route('/uploads/<path:filename>')
def uploaded_files(filename):
    return send_from_directory(UPLOAD_FOLDER, filename)

@app.route('/results/<path:filename>')
def results_files(filename):
    return send_from_directory(RESULTS_FOLDER, filename)

# Rota de upload
@app.route('/upload', methods=['POST'])
def upload():
    if 'image' not in request.files:
        return jsonify({'error': 'No image uploaded'}), 400

    file = request.files['image']
    device_id = request.form.get('device_id', 'desconhecido')
    latitude = float(request.form.get('latitude', 0))
    longitude = float(request.form.get('longitude', 0))

    # sanitize filename to avoid path traversal
    original_name = secure_filename(file.filename or "uploaded.jpg")
    filename = datetime.datetime.now().strftime("%Y%m%d%H%M%S_") + original_name
    file_path = os.path.join(UPLOAD_FOLDER, filename)
    file.save(file_path)

    timestamp = datetime.datetime.now().isoformat()
    detections = []
    has_detection = False
    people_removed = 0

    detected_filename = filename.rsplit('.', 1)[0] + '_detected.jpg'
    detected_path = os.path.join(RESULTS_FOLDER, detected_filename)
    
    no_people_filename = filename.rsplit('.', 1)[0] + '_no_people.jpg'
    no_people_path = os.path.join(RESULTS_FOLDER, no_people_filename)

    image = cv2.imread(file_path)
    if image is None:
        # arquivo inválido
        if os.path.exists(file_path):
            os.remove(file_path)
        return jsonify({'error': 'Imagem inválida ou formato não suportado'}), 400

    print(f"Image loaded: {image.shape}")
    try:
        # Estágio 1: remover pessoas se modelo disponível
        if model_pessoas is not None:
            image_to_detect, people_count = remover_pessoas(image)
            people_removed = people_count
            cv2.imwrite(no_people_path, image_to_detect)
            print(f"People removed: {people_removed}")
        else:
            image_to_detect = image

        # Estágio 2: detectar lixo (exige model_lixo)
        if model_lixo is None:
            # limpa arquivos temporários
            if os.path.exists(file_path):
                os.remove(file_path)
            if os.path.exists(no_people_path):
                os.remove(no_people_path)
            return jsonify({'error': 'Modelo de detecção de lixo não disponível'}), 500

        print("Running detection...")
        results = model_lixo(image_to_detect)
        print(f"Detection results: {len(results)} results")

        # determine class names mapping
        names_map = None
        try:
            names_map = model_lixo.model.names if hasattr(model_lixo, 'model') else None
        except Exception:
            names_map = None

        for r in results:
            print(f"Result: {len(r.boxes)} boxes")
            for box in r.boxes:
                try:
                    class_id = int(box.cls[0])
                    # prefer mapa de nomes do modelo, senão use r.names
                    if names_map and class_id in names_map:
                        class_name = names_map[class_id]
                    else:
                        class_name = r.names[class_id] if hasattr(r, 'names') and class_id in r.names else str(class_id)

                    confidence = float(box.conf[0]) if hasattr(box, 'conf') else float(box.conf)
                    x1, y1, x2, y2 = map(int, box.xyxy[0])

                    # Filtra por classes de lixo (ajuste conforme seu modelo)
                    cname = class_name.lower() if isinstance(class_name, str) else str(class_name)
                    accept = False
                    if DETECT_CLASSES is None or '*' in DETECT_CLASSES:
                        accept = True
                    else:
                        if cname in [c.lower() for c in DETECT_CLASSES]:
                            accept = True

                    # log da detecção (útil para debug)
                    print(f"Detected class='{cname}' conf={confidence:.3f} accept={accept}")

                    if accept:
                        has_detection = True
                        cv2.rectangle(image_to_detect, (x1, y1), (x2, y2), (0, 255, 0), 2)
                        label = f"{class_name} {confidence:.2f}"
                        cv2.putText(image_to_detect, label, (x1, y1-10), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 255, 0), 2)

                        # Salva no banco
                        with sqlite3.connect(DB_PATH) as conn:
                            conn.execute('''
                                INSERT INTO lixo_detectado
                                (image_path, detected_image_path, device_id, latitude, longitude, 
                                 class_id, class_name, confidence, x1, y1, x2, y2, timestamp, people_removed)
                                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                            ''', (
                                file_path, detected_path, device_id, latitude, longitude,
                                class_id, class_name, confidence, float(x1), float(y1), 
                                float(x2), float(y2), timestamp, people_removed
                            ))

                        detections.append({
                            "class_id": class_id,
                            "class_name": class_name,
                            "confidence": confidence,
                            "bbox": [x1, y1, x2, y2],
                            "people_removed": people_removed
                        })
                except Exception:
                    continue

        # Salva imagem final se detectou lixo
        if has_detection:
            cv2.imwrite(detected_path, image_to_detect)
            print(f"Saved detected image: {detected_path}")
        else:
            # Limpa arquivos temporários (ou mantém uploads para debug se configurado)
            if os.path.exists(no_people_path):
                try:
                    os.remove(no_people_path)
                except Exception:
                    pass
            if not KEEP_UPLOADS_FOR_DEBUG:
                if os.path.exists(file_path):
                    try:
                        os.remove(file_path)
                    except Exception:
                        pass
            detected_filename = ""
    except Exception as e:
        # erro durante processamento
        if os.path.exists(file_path):
            os.remove(file_path)
        if os.path.exists(no_people_path):
            os.remove(no_people_path)
        return jsonify({'error': 'Erro ao processar imagem', 'detail': str(e)}), 500

    if has_detection:
        return jsonify({
            'status': 'success', 
            'detections': detections, 
            'analysed_img': detected_filename,
            'people_removed': people_removed
        }), 200
    else:
        return jsonify({
            'status': 'no_detection',
            'message': 'Nenhum lixo detectado',
            'people_removed': people_removed
        }), 200

@app.route('/pontos', methods=['GET'])
def pontos():
    with sqlite3.connect(DB_PATH) as conn:
        cur = conn.cursor()
        # CONSULTA CORRIGIDA - usa detected_image_path que agora existe
        cur.execute('''
            SELECT latitude, longitude, class_name, detected_image_path, timestamp, people_removed
            FROM lixo_detectado 
            WHERE detected_image_path IS NOT NULL
        ''')
        rows = cur.fetchall()
    
    pontos = [
        {
            'lat': row[0],
            'lng': row[1],
            'descricao': f"{row[2]} - {row[4]}",
            'image': os.path.basename(row[3]) if row[3] else "",
            'people_removed': row[5]
        } for row in rows
    ]
    return jsonify(pontos)

if __name__ == '__main__':
    port = int(os.environ.get('PORT', 5000))
    app.run(host='0.0.0.0', port=port, debug=False)