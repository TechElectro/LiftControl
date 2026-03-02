import logging
from fastapi import FastAPI, Request, Response
from fastapi.responses import HTMLResponse
from fastapi.middleware.cors import CORSMiddleware
import sqlite3
import json
import uvicorn
import os
from datetime import datetime

# Configuración de Logging
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s", handlers=[logging.StreamHandler()])
logger = logging.getLogger(__name__)

app = FastAPI(title="PMS Ascensores - Recepción")

app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

DB_FILE = os.getenv("DB_FILE", "hotel_elevator_prod.db")

def init_db():
    try:
        with sqlite3.connect(DB_FILE) as conn:
            cursor = conn.cursor()
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS guest_cards (
                    card_id TEXT PRIMARY KEY,
                    guest_name TEXT,
                    floor_hex TEXT,
                    active INTEGER DEFAULT 1
                )
            ''')
            conn.commit()
        logger.info("Base de datos SQLite inicializada y lista.")
    except Exception as e:
        logger.critical(f"Error crítico al iniciar la DB: {e}")

@app.on_event("startup")
def startup_event():
    init_db()

# --- ENDPOINT: Obtener todas las tarjetas ---
@app.get("/api/get_cards")
async def get_cards():
    try:
        with sqlite3.connect(DB_FILE) as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            cursor.execute("SELECT guest_name, card_id, floor_hex, active FROM guest_cards ORDER BY guest_name")
            cards = [dict(row) for row in cursor.fetchall()]
        return {"status": "success", "data": cards}
    except Exception as e:
        logger.error(f"Error al obtener tarjetas: {e}")
        return {"status": "error", "message": "Error al consultar la base de datos."}

# --- ENDPOINT: Asignar tarjeta ---
@app.post("/api/assign_card")
async def assign_card(request: Request):
    try:
        data = await request.json()
        raw_card_number = int(data['cardNumber'].strip())
        card_id = str(raw_card_number & 0xFFFFFF) 
        guest_name = data['guestName'].strip()
        floor_hex = data['floorHex']
        
        with sqlite3.connect(DB_FILE) as conn:
            cursor = conn.cursor()
            cursor.execute('''
                INSERT OR REPLACE INTO guest_cards (card_id, guest_name, floor_hex, active)
                VALUES (?, ?, ?, 1)
            ''', (card_id, guest_name, floor_hex))
            conn.commit()
            
        logger.info(f"🔑 Tarjeta guardada: Lector USB {raw_card_number} -> Convertida a {card_id} | Pisos Hex: {floor_hex}")
        return {"status": "success", "message": f"Tarjeta asignada exitosamente."}
    except ValueError:
        return {"status": "error", "message": "El ID de la tarjeta debe ser numérico."}
    except Exception as e:
        logger.error(f"Error en asignación de tarjeta: {e}")
        return {"status": "error", "message": f"Error interno: {e}"}

# --- ENDPOINT: Comunicación con el Hardware del Ascensor ---
@app.api_route("/data/Acs.aspx", methods=["GET", "POST"])
async def elevator_controller(request: Request):
    params = request.query_params
    method = params.get("method")
    
    if method == "GetStatus":
        key = params.get("Key", "0")
        response_data = {"IndexCmd": "0", "Key": key}
        return Response(content=f'DATA={json.dumps(response_data, separators=(",", ":"))}', media_type="text/html")
        
    elif method == "SearchCardAcs":
        type_param = params.get("type")
        
        if type_param == "100":
            index_event = params.get("IndexEvent")
            return Response(content=f'DATA={json.dumps({"IndexEvent": index_event}, separators=(",", ":"))}', media_type="text/html")
        else:
            card = params.get("Card", "").strip()
            
            with sqlite3.connect(DB_FILE) as conn:
                cursor = conn.cursor()
                cursor.execute("SELECT floor_hex, guest_name FROM guest_cards WHERE card_id=? AND active=1", (card,))
                result = cursor.fetchone()
            
            if result:
                floor_hex, guest_name = result
                current_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                response_data = {
                    "Card": card, "Systime": current_time, "Voice": ".",
                    "ActIndex": floor_hex, "AcsRes": "1", "Time": "3",
                    "Note": ".", "Name": guest_name[:15]
                }
                logger.info(f"🔓 [ACCESO AUTORIZADO] {guest_name} (Tarjeta: {card})")
            else:
                response_data = {"AcsRes": "0", "ActIndex": "0000000000000000", "Time": "0"}
                logger.warning(f"❌ [ACCESO DENEGADO] Tarjeta desconocida: {card}")
                
            return Response(content=f'DATA={json.dumps(response_data, separators=(",", ":"))}', media_type="text/html")
    
    return Response(status_code=400)

# --- FRONTEND (Actualizado con Checklists y Bitmask) ---
@app.get("/", response_class=HTMLResponse)
async def reception_dashboard():
    return """
    <!DOCTYPE html>
    <html lang="es">
    <head>
        <meta charset="UTF-8">
        <title>Recepción - PMS Hotel</title>
        <style>
            body { font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif; background-color: #f0f2f5; padding: 20px; color: #333; display: flex; gap: 20px; flex-wrap: wrap; justify-content: center; }
            .panel { background: white; padding: 30px; border-radius: 10px; box-shadow: 0 4px 12px rgba(0,0,0,0.05); width: 100%; max-width: 400px; height: fit-content; }
            .table-panel { max-width: 600px; flex-grow: 1; }
            h1, h2 { color: #1a73e8; margin-top: 0; text-align: center; }
            .form-group { margin-bottom: 15px; }
            label { display: block; margin-bottom: 5px; font-weight: bold; font-size: 14px; }
            input[type="text"] { width: 100%; padding: 10px; font-size: 15px; border-radius: 6px; border: 1px solid #ccc; box-sizing: border-box; }
            
            /* Estilos para el nuevo Checklist de Pisos */
            .floors-container { display: grid; grid-template-columns: repeat(2, 1fr); gap: 10px; margin-top: 10px; background: #f8f9fa; padding: 15px; border-radius: 6px; border: 1px solid #e9ecef; }
            .floors-container label { font-weight: normal; cursor: pointer; display: flex; align-items: center; gap: 8px; font-size: 15px; margin: 0; }
            .floors-container input[type="checkbox"] { width: 18px; height: 18px; cursor: pointer; margin: 0; }
            
            button { width: 100%; padding: 12px; font-size: 16px; background-color: #1a73e8; color: white; border: none; border-radius: 6px; cursor: pointer; transition: background 0.3s; margin-top: 15px; font-weight: bold; }
            button:hover { background-color: #1557b0; }
            #notification { margin-top: 20px; padding: 10px; border-radius: 6px; display: none; text-align: center; font-weight: bold; }
            .success { background-color: #d4edda; color: #155724; border: 1px solid #c3e6cb; }
            .error { background-color: #f8d7da; color: #721c24; border: 1px solid #f5c6cb; }
            
            table { width: 100%; border-collapse: collapse; margin-top: 15px; }
            th, td { padding: 12px; text-align: left; border-bottom: 1px solid #ddd; font-size: 14px; }
            th { background-color: #f8f9fa; color: #555; }
            tr:hover { background-color: #f1f3f5; }
            .status-active { color: #28a745; font-weight: bold; }
        </style>
    </head>
    <body>
        
        <div class="panel">
            <h2>Registrar Huésped</h2>
            <form id="cardForm">
                <div class="form-group">
                    <label for="guestName">Nombre del Huésped</label>
                    <input type="text" id="guestName" autocomplete="off" required>
                </div>
                <div class="form-group">
                    <label for="cardNumber">ID Tarjeta (Lector USB)</label>
                    <input type="text" id="cardNumber" autocomplete="off" required>
                </div>
                
                <div class="form-group">
                    <label>Niveles de Acceso Permitidos</label>
                    <div class="floors-container">
                        <label><input type="checkbox" class="floor-check" value="1"> Sotano 1</label>
                        <label><input type="checkbox" class="floor-check" value="2"> Sotano 2</label>
                        <label><input type="checkbox" class="floor-check" value="3"> Piso 3</label>
                        <label><input type="checkbox" class="floor-check" value="4"> Piso 4</label>
                        <label><input type="checkbox" class="floor-check" value="5"> Piso 5</label>
                        <label><input type="checkbox" class="floor-check" value="6"> Piso 6</label>
                        <label><input type="checkbox" class="floor-check" value="7"> Piso 7</label>
                        <label><input type="checkbox" class="floor-check" value="8"> Piso 8</label>
                    </div>
                </div>
                
                <button type="submit" id="submitBtn">Asignar Acceso</button>
            </form>
            <div id="notification"></div>
        </div>

        <div class="panel table-panel">
            <h2>Huéspedes Activos</h2>
            <table>
                <thead>
                    <tr>
                        <th>Huésped</th>
                        <th>ID Ascensor</th>
                        <th>Pisos Permitidos</th>
                        <th>Estado</th>
                    </tr>
                </thead>
                <tbody id="guestsTableBody">
                    </tbody>
            </table>
        </div>

        <script>
            // --- INGENIERÍA INVERSA: Decodifica el string Hex de 16 caracteres a nombres de pisos ---
            function decodeFloorHex(hexStr) {
                try {
                    const val = BigInt('0x' + hexStr);
                    if (val === 0n) return 'Ninguno';
                    
                    let floors = [];
                    // Revisamos bit por bit (hasta 64 pisos soportados por el hardware)
                    for (let i = 0n; i < 64n; i++) {
                        if ((val & (1n << i)) !== 0n) {
                            floors.push('Piso ' + (i + 1n));
                        }
                    }
                    return floors.join(', ');
                } catch(e) {
                    return 'Desconocido';
                }
            }

            async function loadGuests() {
                try {
                    const response = await fetch('/api/get_cards');
                    const result = await response.json();
                    
                    if (result.status === 'success') {
                        const tbody = document.getElementById('guestsTableBody');
                        tbody.innerHTML = ''; 
                        
                        result.data.forEach(guest => {
                            const floorNames = decodeFloorHex(guest.floor_hex);
                            const tr = document.createElement('tr');
                            tr.innerHTML = `
                                <td>${guest.guest_name}</td>
                                <td>${guest.card_id}</td>
                                <td>${floorNames}</td>
                                <td class="status-active">Activo</td>
                            `;
                            tbody.appendChild(tr);
                        });
                    }
                } catch (error) {
                    console.error("Error cargando los huéspedes:", error);
                }
            }

            document.addEventListener("DOMContentLoaded", loadGuests);

            document.getElementById('cardForm').addEventListener('submit', async function(e) {
                e.preventDefault();
                
                // --- GENERADOR DE BITMASK: Convierte los checkboxes seleccionados a Hex ---
                let accessValue = 0n;
                const checkboxes = document.querySelectorAll('.floor-check:checked');
                
                if (checkboxes.length === 0) {
                    alert("Debes seleccionar al menos un piso para otorgar acceso.");
                    return;
                }
                
                checkboxes.forEach(cb => {
                    const floorNum = parseInt(cb.value);
                    // Desplaza el bit a la posición correcta (Piso 1 = bit 0, Piso 2 = bit 1, etc.)
                    accessValue |= (1n << BigInt(floorNum - 1));
                });
                
                // Convierte la suma de bits a Hexadecimal en mayúsculas y rellena con ceros hasta 16 caracteres
                const calculatedFloorHex = accessValue.toString(16).toUpperCase().padStart(16, '0');

                const btn = document.getElementById('submitBtn');
                const notification = document.getElementById('notification');
                
                const payload = {
                    guestName: document.getElementById('guestName').value,
                    cardNumber: document.getElementById('cardNumber').value,
                    floorHex: calculatedFloorHex
                };

                btn.disabled = true;
                btn.textContent = "Procesando...";

                try {
                    const response = await fetch('/api/assign_card', {
                        method: 'POST',
                        headers: {'Content-Type': 'application/json'},
                        body: JSON.stringify(payload)
                    });
                    const result = await response.json();

                    notification.style.display = 'block';
                    if (result.status === 'success') {
                        notification.className = 'success';
                        notification.textContent = '✅ ' + result.message;
                        document.getElementById('cardForm').reset();
                        loadGuests(); 
                    } else {
                        notification.className = 'error';
                        notification.textContent = '❌ ' + result.message;
                    }
                } catch (error) {
                    notification.style.display = 'block';
                    notification.className = 'error';
                    notification.textContent = '❌ Error de red.';
                } finally {
                    btn.disabled = false;
                    btn.textContent = "Asignar Acceso";
                    setTimeout(() => notification.style.display = 'none', 3000);
                }
            });
        </script>
    </body>
    </html>
    """

if __name__ == "__main__":
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=False)