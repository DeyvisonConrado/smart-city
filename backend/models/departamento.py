"""Departamentos e grupos (RS06 a RS11, desenho simples da Fase 8).

- Departamento atende uma lista de categorias de demanda (roteamento por categoria).
- Grupo pertence a um departamento; gestores do departamento são alocados a um grupo.
- Exclusão e inativação são lógicas (`ativo = False`): nada é apagado.
"""
import datetime

from config.extensions import db


class Departamento(db.Model):
    __tablename__ = 'departamentos'

    id = db.Column(db.Integer, primary_key=True)
    nome = db.Column(db.String(80), unique=True, nullable=False)
    descricao = db.Column(db.String(500), nullable=True)
    # Categorias da API atendidas, separadas por vírgula: "ROAD_MAINTENANCE,PUBLIC_LIGHTING".
    categorias = db.Column(db.Text, nullable=False, default='')
    ativo = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime, default=datetime.datetime.utcnow)

    grupos = db.relationship('Grupo', backref='departamento', lazy=True)

    @property
    def lista_categorias(self) -> list[str]:
        return [c.strip() for c in (self.categorias or '').split(',') if c.strip()]

    @lista_categorias.setter
    def lista_categorias(self, valores) -> None:
        self.categorias = ','.join(dict.fromkeys(v.strip() for v in valores if v and v.strip()))

    def to_dict(self):
        return {
            'id': self.id,
            'nome': self.nome,
            'descricao': self.descricao,
            'categorias': self.lista_categorias,
            'ativo': self.ativo,
            'createdAt': self.created_at.isoformat() if self.created_at else None,
        }


class Grupo(db.Model):
    __tablename__ = 'grupos'

    id = db.Column(db.Integer, primary_key=True)
    nome = db.Column(db.String(80), nullable=False)
    departamento_id = db.Column(db.Integer, db.ForeignKey('departamentos.id'), nullable=False, index=True)
    ativo = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime, default=datetime.datetime.utcnow)

    def to_dict(self):
        return {
            'id': self.id,
            'nome': self.nome,
            'departamentoId': self.departamento_id,
            'ativo': self.ativo,
            'createdAt': self.created_at.isoformat() if self.created_at else None,
        }
