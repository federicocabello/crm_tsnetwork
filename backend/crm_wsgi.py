from pathlib import Path
from app import app,mysql
from crm_security import install_security

root=Path(__file__).resolve().parent
install_security(app,mysql,root.parent/'frontend/dist/index.html',root/'hermes-auth-bootstrap.js',Path('/etc/crm-backend/readonly-users.json'))
app.config['DEBUG']=False
application=app
