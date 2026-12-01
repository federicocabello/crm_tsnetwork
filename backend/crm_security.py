"""Production authentication and a strictly read-only Hermes principal."""
import hmac
import json
from pathlib import Path
import re
from flask import current_app,g,jsonify,make_response,request,send_file
from flask_jwt_extended import get_jwt_identity,set_access_cookies,unset_jwt_cookies,verify_jwt_in_request
from werkzeug.security import generate_password_hash,check_password_hash

READ_PATHS=[r'/api/me',r'/api/clientes/buscar',r'/api/clientes/[1-9][0-9]*',r'/api/inicio',r'/api/citas/[1-9][0-9]*/archivos']
ADMIN_PATHS={'/api/configuracion/nuevo-usuario','/api/configuracion/gestion-de-usuarios'}

def password_matches(stored,provided):
 if not isinstance(stored,str) or not isinstance(provided,str):return False
 if stored.startswith(('scrypt:','pbkdf2:')):
  try:return check_password_hash(stored,provided)
  except (ValueError,TypeError):return False
 return hmac.compare_digest(stored.encode(),provided.encode())

def hash_password(value):
 if not isinstance(value,str) or not value:raise ValueError('Password is required')
 return generate_password_hash(value,method='scrypt')

def public_user(row):
 return {k:row.get(k) for k in ['id','user','fullname','rol','habilitado']}

def without_passwords(value):
 if isinstance(value,dict):return {k:without_passwords(v) for k,v in value.items() if k.casefold() not in ['password','password_hash','contrasena']}
 if isinstance(value,list):return [without_passwords(x) for x in value]
 return value

def es_solo_lectura(user_row):
 ids=set()
 ids_file=current_app.config.get('CRM_READONLY_IDS_FILE')
 if ids_file and Path(ids_file).is_file():ids=set(json.loads(Path(ids_file).read_text()).get('ids',[]))
 return str(user_row.get('user','')).casefold()=='hermes-camaras' or user_row['id'] in ids

def install_security(app,mysql,frontend_index,bootstrap_file,readonly_ids_file):
 app.config.update(JWT_TOKEN_LOCATION=['headers','cookies'],JWT_ACCESS_COOKIE_NAME='crm_access',JWT_COOKIE_SECURE=True,JWT_COOKIE_SAMESITE='Lax',JWT_COOKIE_CSRF_PROTECT=True)
 app.config['CRM_READONLY_IDS_FILE']=str(readonly_ids_file)
 jwt=app.extensions['flask-jwt-extended']
 # Bad signature or malformed token defaults to 422, which the frontend does not treat as an expired session.
 @jwt.invalid_token_loader
 def invalid_token(_reason):return jsonify({'error':'Sesion invalida, vuelve a iniciar sesion'}),401
 def current_user():
  ident=get_jwt_identity()
  if not str(ident).isdigit():return None
  cursor=mysql.connection.cursor()
  try:
   cursor.execute('SELECT id, `user`, fullname, rol, habilitado FROM auth WHERE id=%s LIMIT 1',(int(ident),))
   return cursor.fetchone()
  finally:cursor.close()

 @app.before_request
 def authenticate_api_and_files():
  path=request.path
  if not (path.startswith('/api/') or path.startswith('/uploads/')):return None
  if request.method=='OPTIONS':return ('',204)
  if path=='/api/login' and request.method=='POST':return None
  # Existing public candidate form; its administration still requires a session.
  if path=='/api/reclutamiento/postular' and request.method=='POST':return None
  if path=='/api/session-cookie' and request.method=='DELETE':return None
  verify_jwt_in_request()
  user=current_user()
  if not user or not bool(user.get('habilitado')):return jsonify({'error':'Usuario no autorizado o deshabilitado'}),401
  g.crm_current_user=public_user(user)
  readonly=es_solo_lectura(user)
  if readonly and path!='/api/session-cookie':
   if request.method not in ['GET','HEAD'] or not any(re.fullmatch(pattern,path) for pattern in READ_PATHS):return jsonify({'error':'Cuenta de consulta: operacion no permitida'}),403
  if (path in ADMIN_PATHS or path.startswith('/api/configuracion/permisos/')) and user.get('rol') not in ['administrador','superadmin']:return jsonify({'error':'Se requiere permiso de administrador'}),403
  return None

 @app.route('/api/session-cookie',methods=['POST','DELETE'])
 def hermes_session_cookie():
  response=make_response('',204)
  if request.method=='DELETE':unset_jwt_cookies(response)
  else:
   authorization=request.headers.get('Authorization','')
   token=authorization.split(None,1)[1] if authorization.startswith('Bearer ') else request.cookies.get('crm_access')
   if not token:return jsonify({'error':'Falta token de sesion'}),401
   set_access_cookies(response,token)
  response.headers['Cache-Control']='no-store';return response

 @app.get('/assets/hermes-auth-bootstrap.js')
 def hermes_auth_bootstrap():
  response=send_file(bootstrap_file,mimetype='application/javascript',conditional=False)
  response.headers['Cache-Control']='no-store';return response

 @app.after_request
 def secure_responses(response):
  if request.path=='/api/login' and response.status_code==200 and response.is_json:
   data=response.get_json(silent=True) or {};token=data.get('access_token')
   if token:set_access_cookies(response,token)
  if request.path=='/api/me' and response.status_code==200 and hasattr(g,'crm_current_user'):response.set_data(app.json.dumps({'user':g.crm_current_user}))
  if request.path.startswith('/api/configuracion') and response.is_json:
   data=response.get_json(silent=True)
   if data is not None:response.set_data(app.json.dumps(without_passwords(data)))
  is_spa=not request.path.startswith(('/api/','/assets/','/uploads/')) and '.' not in request.path.rsplit('/',1)[-1]
  if is_spa and (response.mimetype=='text/html' or response.status_code==304) and request.method in ['GET','HEAD']:
   # A fresh entry document is required even when the previous SPA HTML was cached.
   html=Path(frontend_index).read_text()
   if 'id="root"' in html or "id='root'" in html:
    script='<script src="/assets/hermes-auth-bootstrap.js"></script>'
    if script not in html:html=html.replace('<head>','<head>'+script,1)
    response=make_response(html,200);response.headers['Content-Type']='text/html; charset=utf-8';response.headers['Cache-Control']='no-store'
  response.headers['X-Content-Type-Options']='nosniff'
  if request.path.startswith('/api/'):response.headers['Cache-Control']='no-store'
  return response
