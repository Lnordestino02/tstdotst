// Inicializa o mapa com centro no Brasil
const map = L.map('map').setView([-14.2350, -51.9253], 4);
let marcadorAtual = null; // Para controlar o marcador atual
let markersGroup = L.layerGroup().addTo(map); // grupo para limpar marcadores

// Adiciona o mapa base (OpenStreetMap)
L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
    attribution: '© OpenStreetMap contributors'
}).addTo(map);

// FUNÇÃO PARA MOSTRAR LOCALIZAÇÃO NO MAPA
function mostrarNoMapa(lat, lng, endereco) {
    // Remove marcador anterior se existir
    if (marcadorAtual) {
        map.removeLayer(marcadorAtual);
    }
    const latitude = parseFloat(lat);
    const longitude = parseFloat(lng);

    // Adiciona novo marcador
    marcadorAtual = L.marker([latitude, longitude])
        .addTo(map)
        .bindPopup(`
            <div style="text-align: center;">
                <strong>📍 Localização Selecionada</strong><br>
                <small>${endereco}</small>
            </div>
        `)
        .openPopup();

    // Centraliza o mapa no marcador com zoom adequado
    map.setView([latitude, longitude], 15);

    console.log('Localização mostrada no mapa:', latitude, longitude);
}

// Sistema de autocompletar para endereços
document.addEventListener('DOMContentLoaded', function() {
    const enderecoInput = document.getElementById('endereco');
    const suggestionsBox = document.getElementById('suggestionsBox');
    const loadingIndicator = document.getElementById('loading');
    let searchTimeout;

    // Função para buscar sugestões na API do OpenStreetMap
    async function fetchSuggestions(query) {
        if (query.length < 2) {
            return [];
        }
        try {
            loadingIndicator.style.display = 'block';
            const response = await fetch(
                `https://nominatim.openstreetmap.org/search?format=json&q=${encodeURIComponent(query)}&addressdetails=1&limit=5&accept-language=pt`
            );
            if (!response.ok) {
                throw new Error('Erro na requisição');
            }
            const data = await response.json();
            return data;
        } catch (error) {
            console.error('Erro ao buscar sugestões:', error);
            return [];
        } finally {
            loadingIndicator.style.display = 'none';
        }
    }

    // Função para mostrar sugestões
    function showSuggestions(suggestions) {
        suggestionsBox.innerHTML = '';
        if (suggestions.length === 0) {
            suggestionsBox.style.display = 'none';
            return;
        }
        suggestions.forEach(place => {
            const div = document.createElement('div');
            const displayText = place.display_name.length > 80 
                ? place.display_name.substring(0, 80) + '...' 
                : place.display_name;
            div.innerHTML = `
                <div class="suggestion-item" style="display:flex;align-items:center;cursor:pointer;">
                    <div class="suggestion-icon" style="margin-right:8px;">📍</div>
                    <div class="suggestion-text">
                        <div>${displayText}</div>
                        <div class="suggestion-detail" style="font-size:12px;color:#888;">${place.type || 'Localização'}</div>
                    </div>
                </div>
            `;
            div.addEventListener('click', () => {
                enderecoInput.value = place.display_name;
                suggestionsBox.style.display = 'none';
                // Preenche os campos lat/lng
                document.getElementById('latitude').value = place.lat;
                document.getElementById('longitude').value = place.lon;
                // Mostra no mapa
                mostrarNoMapa(place.lat, place.lon, place.display_name);
            });
            suggestionsBox.appendChild(div);
        });
        suggestionsBox.style.display = 'block';
    }

    // Evento de digitação para buscar sugestões
    enderecoInput.addEventListener('input', function(e) {
        const query = e.target.value;
        clearTimeout(searchTimeout);
        searchTimeout = setTimeout(async () => {
            const suggestions = await fetchSuggestions(query);
            showSuggestions(suggestions);
        }, 400);
    });

    // Esconde sugestões ao perder foco
    enderecoInput.addEventListener('blur', function() {
        setTimeout(() => { suggestionsBox.style.display = 'none'; }, 200);
    });

    // Tenta preencher coordenadas automaticamente ao carregar a página
    if ("geolocation" in navigator) {
        navigator.geolocation.getCurrentPosition(
            function(position) {
                const latEl = document.getElementById('latitude');
                const lngEl = document.getElementById('longitude');
                if (latEl && lngEl && !latEl.value && !lngEl.value) {
                    latEl.value = position.coords.latitude;
                    lngEl.value = position.coords.longitude;
                }
            },
            function(error) {
                // não mostra alert desnecessário — silencioso
                console.warn("Geolocation unavailable:", error && error.message);
            }
        );
    }
});

// Função para carregar pontos do backend
function carregarPontos() {
    fetch('/pontos')
        .then(resp => resp.json())
        .then(pontos => {
            // limpa marcadores antigos
            markersGroup.clearLayers();
            pontos.forEach(ponto => {
                if (ponto.lat && ponto.lng) {
                    const lat = parseFloat(ponto.lat);
                    const lng = parseFloat(ponto.lng);
                    if (Number.isNaN(lat) || Number.isNaN(lng)) return;

                    // Mostra a imagem analisada se existir, senão, a original
                    const imgSrc = ponto.image
                        ? (ponto.image.endsWith('_detected.jpg') ? `/results/${ponto.image}` : `/uploads/${ponto.image}`)
                        : "";

                    const descricao = ponto.descricao || '';
                    const popupHtml = `
                        <div style="max-width:220px">
                            <div><strong>Descrição:</strong> ${descricao}</div>
                            ${imgSrc ? `<div style="margin-top:6px"><img src="${imgSrc}" style="width:100%; border-radius:6px;"></div>` : ''}
                            ${typeof ponto.people_removed !== 'undefined' ? `<div style="margin-top:6px;font-size:12px;color:#666">Pessoas removidas: ${ponto.people_removed}</div>` : ''}
                        </div>`;

                    const m = L.marker([lat, lng])
                        .bindPopup(popupHtml);
                    markersGroup.addLayer(m);
                }
            });
        })
        .catch(err => console.warn('Erro ao carregar pontos:', err));
}

// Carrega pontos ao abrir a página
carregarPontos();

document.getElementById('uploadForm').addEventListener('submit', function(e) {
    e.preventDefault();
    const form = e.target;
    const latInput = document.getElementById('latitude');
    const lngInput = document.getElementById('longitude');
    const manualFields = document.getElementById('manual-fields');
    const enderecoInput = document.getElementById('endereco');

    // Se não temos lat/lng, é a primeira submissão
    if (!latInput.value || !lngInput.value) {
        // Se campo manual ainda não está aberto, pergunta ao usuário
        if (manualFields.style.display === "none") {
            if (confirm('Você deseja rastrear a localização automaticamente?\n(OK para rastrear, Cancelar para digitar manualmente)')) {
                // Geolocalização automática
                if ("geolocation" in navigator) {
                    document.getElementById('upload-msg').innerText = 'Obtendo localização...';
                    navigator.geolocation.getCurrentPosition(function(position) {
                        latInput.value = position.coords.latitude;
                        lngInput.value = position.coords.longitude;
                        enviarFormulario(form);
                    }, function() {
                        document.getElementById('upload-msg').innerText = 'Permita o acesso à localização para enviar!';
                    });
                } else {
                    document.getElementById('upload-msg').innerText = 'Geolocalização não suportada.';
                }
            } else {
                // Mostra campo manual para endereço
                manualFields.style.display = '';
                enderecoInput.required = true;
                enderecoInput.focus();
                document.getElementById('upload-msg').innerText = 'Digite o endereço (cidade, bairro, rua) e clique em Enviar novamente.';
            }
        } else {
            // Usuário optou por endereço manual, então precisamos geocodificar
            if (!enderecoInput.value.trim()) {
                document.getElementById('upload-msg').innerText = 'Por favor, digite o endereço completo!';
                return;
            }
            document.getElementById('upload-msg').innerText = 'Buscando localização...';
            fetch(`https://nominatim.openstreetmap.org/search?format=json&q=${encodeURIComponent(enderecoInput.value)}`)
                .then(res => res.json())
                .then(data => {
                    if (data && data[0]) {
                        latInput.value = data[0].lat;
                        lngInput.value = data[0].lon;
                        mostrarNoMapa(data[0].lat, data[0].lon, enderecoInput.value);
                        enviarFormulario(form);
                        // Limpa para próximo envio
                        enderecoInput.value = '';
                        manualFields.style.display = 'none';
                        enderecoInput.required = false;
                    } else {
                        document.getElementById('upload-msg').innerText = 'Endereço não encontrado. Tente ser mais específico!';
                    }
                })
                .catch(() => {
                    document.getElementById('upload-msg').innerText = 'Erro ao buscar endereço!';
                });
        }
    } else {
        // Já temos lat/lng: pode enviar!
        enviarFormulario(form);
    }
});

function enviarFormulario(form) {
    const data = new FormData(form);
    document.getElementById('upload-msg').innerText = 'Enviando...';

    fetch('/upload', {
        method: 'POST',
        body: data
    })
    .then(resp => resp.json())
    .then(result => {
        document.getElementById('upload-msg').innerText = 'Enviado com sucesso!';
        form.reset();
        document.getElementById('latitude').value = '';
        document.getElementById('longitude').value = '';
        document.getElementById('manual-fields').style.display = 'none';
        document.getElementById('endereco').required = false;
        if (typeof carregarPontos === 'function') carregarPontos();
        if(result.analysed_img) {
            document.getElementById('upload-msg').innerHTML +=
                `<br><a href="/results/${result.analysed_img}" target="_blank">Ver imagem analisada</a>`;
        }
    })
    .catch(() => {
        document.getElementById('upload-msg').innerText = 'Erro ao enviar!';
    });
}

// EXIF da foto (opcional, pode implementar depois)
const cameraInputEl = document.getElementById('cameraInput');
if (cameraInputEl) {
    cameraInputEl.addEventListener('change', function(e) {
        // Pode adicionar leitura de EXIF se quiser pegar geo da foto
    });
}

// carrega pontos ao abrir a página
document.addEventListener('DOMContentLoaded', carregarPontos);