"""
PDF Processor Server with Google Drive upload built-in.
Accepts: POST /process  { "base64": "..." }
Returns:              { "base64": "...", "filename": "...", "driveUrl": "..." }

First run: opens browser once for Google OAuth — stores token in google_token.json.
Subsequent runs: uses stored token automatically.
"""

from http.server import HTTPServer, BaseHTTPRequestHandler
import json
import base64
import tempfile
import os
import subprocess
import io

from google.oauth2.credentials import Credentials
from google.auth.transport.requests import Request
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.http import MediaIoBaseUpload

PORT = 4444
SCRIPT_PATH    = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'reeliable-pdf-processor.py')
CLIENT_SECRET  = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'client_secret_desktop.json')
TOKEN_PATH     = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'google_token.json')
DRIVE_FOLDER_ID = '1hvQv990_rNHbFKjPwQLgI8VtQP_Gq0OK'
SCOPES = ['https://www.googleapis.com/auth/drive']


def get_drive_service():
    creds = None
    if os.path.exists(TOKEN_PATH):
        creds = Credentials.from_authorized_user_file(TOKEN_PATH, SCOPES)
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            flow = InstalledAppFlow.from_client_secrets_file(CLIENT_SECRET, SCOPES)
            creds = flow.run_local_server(port=8085)
        with open(TOKEN_PATH, 'w') as token:
            token.write(creds.to_json())
    return build('drive', 'v3', credentials=creds)


def upload_to_drive(service, file_bytes, filename):
    file_metadata = {
        'name': filename,
        'parents': [DRIVE_FOLDER_ID]
    }
    media = MediaIoBaseUpload(
        io.BytesIO(file_bytes),
        mimetype='application/pdf',
        resumable=False
    )
    uploaded = service.files().create(
        body=file_metadata,
        media_body=media,
        fields='id, webViewLink'
    ).execute()
    return uploaded.get('webViewLink', '')


class PDFHandler(BaseHTTPRequestHandler):

    def log_message(self, format, *args):
        pass

    def _respond(self, code, body):
        payload = json.dumps(body).encode()
        self.send_response(code)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def do_GET(self):
        if self.path == '/health':
            self._respond(200, {'status': 'ok'})
        else:
            self._respond(404, {'error': 'not found'})

    def do_POST(self):
        if self.path != '/process':
            self._respond(404, {'error': 'not found'})
            return

        try:
            length = int(self.headers.get('Content-Length', 0))
            body = json.loads(self.rfile.read(length))
            pdf_b64 = body.get('base64')
            if not pdf_b64:
                self._respond(400, {'error': 'missing base64 field'})
                return

            pdf_bytes = base64.b64decode(pdf_b64)

            # Write input to temp dir, run processor script
            tmp_dir = tempfile.mkdtemp()
            input_path = os.path.join(tmp_dir, 'input.pdf')
            with open(input_path, 'wb') as f:
                f.write(pdf_bytes)

            python_exe = r'C:\Users\rahul\AppData\Local\Programs\Python\Python313\python.exe'
            result = subprocess.run(
                [python_exe, SCRIPT_PATH, input_path, '--output_dir', tmp_dir],
                capture_output=True, text=True, timeout=120
            )

            output_path = None
            for line in result.stdout.splitlines():
                if line.startswith('OUTPUT_PATH:'):
                    output_path = line.replace('OUTPUT_PATH:', '').strip()
                    break

            if not output_path or not os.path.exists(output_path):
                self._respond(500, {
                    'error': 'Script did not produce output',
                    'stdout': result.stdout,
                    'stderr': result.stderr
                })
                return

            with open(output_path, 'rb') as f:
                result_bytes = f.read()

            result_b64 = base64.b64encode(result_bytes).decode('utf-8')
            filename = os.path.basename(output_path)

            # Upload to Google Drive
            drive_url = ''
            try:
                service = get_drive_service()
                drive_url = upload_to_drive(service, result_bytes, filename)
                print(f'✅ Uploaded to Drive: {filename} → {drive_url}')
            except Exception as e:
                print(f'⚠️  Drive upload failed: {e}')
                # Don't fail the whole request — still return the base64

            self._respond(200, {
                'base64': result_b64,
                'filename': filename,
                'driveUrl': drive_url
            })

        except Exception as e:
            self._respond(500, {'error': str(e)})


if __name__ == '__main__':
    print(f'🔐 Initializing Google Drive auth...')
    try:
        get_drive_service()
        print(f'✅ Google Drive auth OK')
    except Exception as e:
        print(f'⚠️  Drive auth failed: {e} — server will still start')

    server = HTTPServer(('0.0.0.0', PORT), PDFHandler)
    print(f'✅ PDF Processor Server running on http://localhost:{PORT}')
    print(f'   Script: {SCRIPT_PATH}')
    print('   Press Ctrl+C to stop\n')
    server.serve_forever()
