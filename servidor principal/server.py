import time
import hmac
import hashlib
import base64
import json
import requests
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from flask import Flask, request, render_template_string, redirect, url_for, flash, session

app = Flask(__name__)
app.secret_key = 'CHAVE_SUPER_SECRETA_TROQUE_ISSO'  # Usado para assinar cookies e tokens


ESP_IP = "http://10.3.141.146"  
SMTP_SERVER = "smtp.gmail.com"   # Exemplo para Gmail
SMTP_PORT = 587
EMAIL_SENDER = "rafaelpascz@@gmail.com"
EMAIL_PASSWORD = "jnvg ygpj trzb kgsn" 
ENABLE_REAL_EMAIL = True 

# Lista de emails permitidos
ALLOWED_USERS = []
EXPIRATION_TIME_SECS = 900

def ler_emails_autorizados():
    global ALLOWED_USERS
    ALLOWED_USERS = []
    try:
        with open("./emails_autorizados.txt", "r") as f:
            lines = f.readlines()
            for line in lines:
                if line.strip():
                    ALLOWED_USERS.append(line.strip())
    except FileNotFoundError:
        print("Arquivo emails_autorizados.txt não encontrado. Ninguém conseguirá logar.")

# Templates HTML embutidos para manter arquivo único
LOGIN_TEMPLATE = """
<!DOCTYPE html>
<html>
<head>
    <title>Login Seguro</title>
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <style>
        body { font-family: sans-serif; display: flex; justify-content: center; align-items: center; height: 100vh; background: #f0f2f5; }
        .card { background: white; padding: 2rem; border-radius: 8px; box-shadow: 0 4px 6px rgba(0,0,0,0.1); text-align: center; }
        input { padding: 10px; margin: 10px 0; width: 100%; box-sizing: border-box; }
        button { padding: 10px 20px; background: #007bff; color: white; border: none; border-radius: 4px; cursor: pointer; width: 100%; }
        button:hover { background: #0056b3; }
        .msg { color: green; margin-bottom: 10px; }
        .err { color: red; margin-bottom: 10px; }
    </style>
</head>
<body>
    <div class="card">
        <h2>Controle de Acesso</h2>
        {% with messages = get_flashed_messages(with_categories=true) %}
          {% if messages %}
            {% for category, message in messages %}
              <div class="{{ category }}">{{ message }}</div>
            {% endfor %}
          {% endif %}
        {% endwith %}
        <form method="POST" action="/login">
            <input type="email" name="email" placeholder="Seu email autorizado" required>
            <button type="submit">Receber Link de Acesso</button>
        </form>
    </div>
</body>
</html>
"""

DASHBOARD_TEMPLATE = """
<!DOCTYPE html>
<html>
<head>
    <title>Painel de Controle</title>
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <style>
        body { font-family: sans-serif; text-align: center; padding-top: 30px; background: #2c3e50; color: white; }
        .btn-container { display: flex; flex-direction: column; gap: 20px; align-items: center; }
        button { 
            padding: 20px 40px; font-size: 1.5rem; border: none; border-radius: 10px; cursor: pointer; transition: transform 0.1s; 
            width: 80%; max-width: 300px;
        }
        button:active { transform: scale(0.95); }
        .btn-open { background-color: #2ecc71; color: white; }
        .btn-close { background-color: #e74c3c; color: white; }
        
        /* Estilos do Status */
        .status-box {
            margin: 20px auto 30px auto;
            padding: 15px;
            background: rgba(0,0,0,0.2);
            border-radius: 10px;
            width: 80%;
            max-width: 300px;
        }
        .status-title { font-size: 0.9rem; color: #bdc3c7; margin-bottom: 5px; }
        .status-value { font-size: 1.5rem; font-weight: bold; text-transform: uppercase; }
        .st-open { color: #2ecc71; }
        .st-closed { color: #e74c3c; }
        .st-unknown { color: #95a5a6; }

        #log-msg { margin-top: 20px; font-size: 1rem; min-height: 30px; }
        .logout { margin-top: 40px; color: #bdc3c7; text-decoration: none; display: inline-block;}
    </style>
</head>
<body>
    <h1>Controle da Porta</h1>
    <p>Bem-vindo, {{ email }}</p>
    
    <!-- Indicador de Status -->
    <div class="status-box">
        <div class="status-title">STATUS ATUAL</div>
        <div id="status-indicator" class="status-value st-unknown">---</div>
    </div>

    <div class="btn-container">
        <button class="btn-open" onclick="sendCommand('open')">ABRIR</button>
        <button class="btn-close" onclick="sendCommand('close')">FECHAR</button>
    </div>

    <div id="log-msg"></div>
    
    <a href="/logout" class="logout">Sair</a>

    <script>
        function sendCommand(action) {
            const logDiv = document.getElementById('log-msg');
            const statusInd = document.getElementById('status-indicator');
            
            logDiv.innerText = "Enviando comando...";
            logDiv.style.color = "#bdc3c7";
            
            fetch('/api/control/' + action, { method: 'POST' })
                .then(response => response.json())
                .then(data => {
                    // Atualiza mensagem de log
                    if(data.success) {
                        logDiv.innerText = data.message;
                        logDiv.style.color = "#2ecc71";
                    } else {
                        logDiv.innerText = "Erro: " + data.message;
                        logDiv.style.color = "#e74c3c";
                    }

                    // Atualiza o indicador visual baseado na resposta do ESP
                    if (data.state === 'open') {
                        statusInd.innerText = "ABERTO";
                        statusInd.className = "status-value st-open";
                    } else if (data.state === 'closed') {
                        statusInd.innerText = "FECHADO";
                        statusInd.className = "status-value st-closed";
                    } else {
                        statusInd.innerText = "?";
                        statusInd.className = "status-value st-unknown";
                    }
                })
                .catch(err => {
                    logDiv.innerText = "Erro de conexão com servidor.";
                    logDiv.style.color = "#e74c3c";
                });
        }
    </script>
</body>
</html>
"""

# --- FUNÇÕES AUXILIARES ---

def generate_token(email):
    """Gera um token simples baseado em tempo e assinatura"""
    timestamp = int(time.time())
    payload = f"{email}|{timestamp}"
    signature = hmac.new(app.secret_key.encode(), payload.encode(), hashlib.sha256).hexdigest()
    token_data = f"{payload}|{signature}"
    return base64.urlsafe_b64encode(token_data.encode()).decode()

def verify_token(token):
    """Verifica se o token é válido e não expirou (validade de 15 min)"""
    try:
        token_decoded = base64.urlsafe_b64decode(token).decode()
        email, timestamp, signature = token_decoded.split('|')

        payload = f"{email}|{timestamp}"
        expected_sig = hmac.new(app.secret_key.encode(), payload.encode(), hashlib.sha256).hexdigest()
        
        if hmac.compare_digest(signature, expected_sig):

            if int(time.time()) - int(timestamp) < EXPIRATION_TIME_SECS:
                return email
    except:
        return None
    return None

def send_email_link(to_email, link):
    try:
        msg = MIMEMultipart()
        msg['From'] = EMAIL_SENDER
        msg['To'] = to_email
        msg['Subject'] = "Seu Link de Acesso ao Controle"
        
        body = f"Clique aqui para acessar o controle: {link}\n\nEste link expira em 15 minutos."
        msg.attach(MIMEText(body, 'plain'))
        
        server = smtplib.SMTP(SMTP_SERVER, SMTP_PORT)
        server.starttls()
        server.login(EMAIL_SENDER, EMAIL_PASSWORD)
        text = msg.as_string()
        server.sendmail(EMAIL_SENDER, to_email, text)
        server.quit()
        return True
    except Exception as e:
        print(f"Erro ao enviar email: {e}")
        return False

# --- ROTAS ---
@app.route('/', methods=['GET'])
def index():
    session.pop('user', None) 
    
    return render_template_string(LOGIN_TEMPLATE)

@app.route('/login', methods=['POST'])
def login():
    global ALLOWED_USERS
    email = request.form.get('email')
    ler_emails_autorizados()
    if email in ALLOWED_USERS:
        token = generate_token(email)
        link = url_for('magic_login', token=token, _external=True)
        
        if send_email_link(email, link):
            flash('Link de acesso enviado!', 'msg')
        else:
            flash('Erro ao enviar email.', 'err')
    else:
        flash('Email não cadastrado.', 'err')
    
    return redirect(url_for('index'))

@app.route('/auth/<token>')
def magic_login(token):    
    email = verify_token(token)
    if email:
        session['user'] = email
        return redirect(url_for('dashboard'))
    else:
        return "Link inválido ou expirado.", 403

@app.route('/dashboard')
def dashboard():
    if 'user' not in session:
        return redirect(url_for('index'))
    return render_template_string(DASHBOARD_TEMPLATE, email=session['user'])

@app.route('/api/control/<action>', methods=['POST'])
def control_esp(action):
    if 'user' not in session:
        return {"success": False, "message": "Não autorizado", "state": "unknown"}, 401
    
    if action not in ['open', 'close']:
        return {"success": False, "message": "Ação inválida", "state": "unknown"}, 400

    # Enviar requisição para o ESP8266
    try:
        url = f"{ESP_IP}/{action}"
        print(f"Enviando comando para ESP: {url}")
        
        # Faz a requisição ao Arduino
        # O Arduino retorna texto puro: "open", "close", "Já está aberto", etc.
        resp = requests.get(url, timeout=5)
        
        if resp.status_code == 200:
            esp_text = resp.text.lower()
            
            # Lógica para determinar o estado baseado na resposta textual do ESP
            new_state = "unknown"
            if "open" in esp_text or "aberta" in esp_text:
                new_state = "open"
            elif "close" in esp_text or "fechada" in esp_text:
                new_state = "closed"
            
            return {
                "success": True, 
                "message": f"Resposta da Porta: {resp.text}",
                "state": new_state
            }
        else:
            return {
                "success": False, 
                "message": f"ESP retornou erro: {resp.status_code}",
                "state": "unknown"
            }
            
    except requests.exceptions.RequestException as e:
        print(f"Erro ao conectar com ESP: {e}")
        return {
            "success": False, 
            "message": "Não foi possível conectar ao ESP8266.",
            "state": "unknown"
        }

@app.route('/logout')
def logout():
    session.pop('user', None)
    return redirect(url_for('index'))

if __name__ == '__main__':
    # host='0.0.0.0' permite acesso de outros dispositivos na mesma rede
    app.run(debug=True, host='0.0.0.0', port=5000)