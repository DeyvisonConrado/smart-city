from config.extensions import db, bcrypt
import datetime

class User(db.Model):
    __tablename__ = 'users'

    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(50), nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password_hash = db.Column(db.String(128), nullable=False)
    role = db.Column(db.String(20), nullable=False, default='cidadao')  # 'cidadao', 'gestor' ou 'admin'
    # Fase 8 (RS06, RS09, RS11): departamento do gestor e grupo em que ele está alocado.
    departamento_id = db.Column(db.Integer, db.ForeignKey('departamentos.id'), nullable=True, index=True)
    grupo_id = db.Column(db.Integer, db.ForeignKey('grupos.id'), nullable=True, index=True)
    # Expo push token do aparelho logado (ExponentPushToken[...]); limpo no logout.
    push_token = db.Column(db.String(255), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.datetime.utcnow)
    # RS14/LGPD: quando a conta foi excluída pelo titular (dados pessoais anonimizados).
    anonimizado_em = db.Column(db.DateTime, nullable=True)
    # cria uma lista de demandas associadas a este usuário.
    demandas = db.relationship('Demanda', backref='autor', lazy=True)
    def __init__(self, username, email, password, role='cidadao'):
        self.username = username
        self.email = email
        self.password_hash = bcrypt.generate_password_hash(password).decode('utf-8')
        self.role = role

    def check_password(self, password):
        try:
            return bcrypt.check_password_hash(self.password_hash, password)
        except ValueError:
            # bcrypt recusa senhas acima de 72 bytes: tratar como senha incorreta.
            return False

    def to_dict(self):
        return {
            'id': self.id,
            'username': self.username,
            'email': self.email,
            'role': self.role,
            'created_at': self.created_at.isoformat()
        }
    
    @staticmethod
    def get_user_by_username(username):
        return User.query.filter_by(username=username).first()

    @staticmethod
    def get_user_by_email(email):
        return User.query.filter_by(email=email).first()
    
    @staticmethod
    def add(new_user : dict[str,str]):
        user = User(
                username=new_user['username'],
                email=new_user['email'],
                password=new_user['password'],
                role=new_user['role']
            )
        try:
            db.session.add(user)
            db.session.commit()
            return user
        except Exception as e:
            return False

    # RS17: lista fixa do que o próprio usuário pode mudar. Papel, e-mail, id e hash ficam de fora.
    CAMPOS_ATUALIZAVEIS = ('username', 'password')

    def update(self, data: dict):
        """
        Atualiza nome e/ou senha (hash automático da senha). Outros campos são ignorados.
        """
        for key, value in data.items():
            if key not in self.CAMPOS_ATUALIZAVEIS:
                continue
            if key == 'password':
                self.password_hash = bcrypt.generate_password_hash(value).decode('utf-8')
            else:
                setattr(self, key, value)
        
        try:
            db.session.commit()
            return True
        except Exception:
            db.session.rollback()
            return False

