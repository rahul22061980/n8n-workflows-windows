# Startup Guide — Windows (After Machine Restart)

Run these in order in **Command Prompt** or **PowerShell**.

---

## 1. Evolution API

```cmd
cd C:\Myspace\Tech\n8n\evolution-api
start /B npm run start > evolution.log 2>&1
```

Verify:
```cmd
curl http://localhost:8080
```

---

## 2. PDF Processor Server

```cmd
cd C:\Myspace\Tech\n8n
start /B python pdf_processor_server.py > pdf_processor.log 2>&1
```

Verify:
```cmd
curl http://127.0.0.1:4444/health
```
Expected: `{"status": "ok"}`

---

## 3. n8n

```cmd
set NODE_FUNCTION_ALLOW_BUILTIN=fs,path,child_process
start /B n8n start > n8n.log 2>&1
```

Or in PowerShell:
```powershell
$env:NODE_FUNCTION_ALLOW_BUILTIN="fs,path,child_process"
Start-Process n8n -ArgumentList "start" -RedirectStandardOutput "n8n.log" -WindowStyle Hidden
```

Open in browser: http://localhost:5678

---

## Status Check

```cmd
curl http://localhost:8080
curl http://127.0.0.1:4444/health
curl http://localhost:5678/healthz
```

---

## Stop Everything

```cmd
taskkill /F /IM node.exe
taskkill /F /IM python.exe
```

---

## First-Time Setup on Windows

### Copy these files to `C:\Myspace\Tech\n8n\`:
- `pdf_processor_server.py`
- `reeliable-pdf-processor.py`

### Install Python dependencies:
```cmd
pip install opencv-python-headless pymupdf Pillow img2pdf
```

### Configure Evolution API `.env`:
```
DATABASE_CONNECTION_URI='postgresql://USER:PASS@localhost:5432/evolution_db?schema=evolution_api'
CACHE_REDIS_ENABLED=true
CACHE_REDIS_URI=redis://localhost:6379
AUTHENTICATION_API_KEY=YOUR_KEY_HERE
N8N_ENABLED=true
```

### Set webhook on Evolution API instance:
```cmd
curl -X POST http://localhost:8080/webhook/set/klephant-9871670077 ^
  -H "apikey: YOUR_EVOLUTION_API_KEY" ^
  -H "Content-Type: application/json" ^
  -d "{\"webhook\":{\"enabled\":true,\"url\":\"http://localhost:5678/webhook/whatsapp-webhook\",\"webhookByEvents\":false,\"base64\":true,\"events\":[\"MESSAGES_UPSERT\",\"MESSAGES_UPDATE\",\"CONNECTION_UPDATE\"]}}"
```

---

## Workflow Import

1. Start n8n → open http://localhost:5678
2. **Workflows → Import from file**
3. Select `bluedart-whatsapp-workflow-WINDOWS.json`
4. In the workflow, replace `YOUR_EVOLUTION_API_KEY` in:
   - **Fetch PDF Base64** node → Headers → apikey
   - **Send back to WhatsApp** node → Headers → apikey
5. Connect **Google Drive** credential (OAuth2)
6. **Activate** the workflow (toggle top-right)

---

## Key Info

| Service        | URL / Port            | Notes                        |
|----------------|-----------------------|------------------------------|
| Evolution API  | http://localhost:8080 | apikey: set in .env          |
| n8n            | http://localhost:5678 | —                            |
| PDF Processor  | http://127.0.0.1:4444 | Python server, always needed |

## WhatsApp Instance (Windows)

- Instance name: `klephant-9871670077`
- Number: `919871670077`
- Webhook: `http://localhost:5678/webhook/whatsapp-webhook`
