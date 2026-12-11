from datetime import datetime, timezone

from config.extensions import db


class AuditLog(db.Model):
    """Trilha de auditoria (RS01 a RS07, RS12, RS17): somente escrita.

    Não existe rota de atualização nem de exclusão para esta tabela. Nunca gravar senha,
    hash, token ou corpo bruto de requisição em `before`/`after`.
    """
    __tablename__ = 'audit_log'

    id = db.Column(db.Integer, primary_key=True)
    created_at = db.Column(db.DateTime, nullable=False, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None), index=True)
    actor_id = db.Column(db.Integer, nullable=True, index=True)
    actor_email = db.Column(db.String(120), nullable=True)
    # Ex.: demanda.create, demanda.update, demanda.delete, demanda.status_change,
    # auth.login_failed, security.forbidden, security.privilege_escalation_attempt
    action = db.Column(db.String(80), nullable=False, index=True)
    entity_type = db.Column(db.String(40), nullable=True)
    entity_id = db.Column(db.String(64), nullable=True)
    before = db.Column(db.JSON, nullable=True)
    after = db.Column(db.JSON, nullable=True)
    ip = db.Column(db.String(45), nullable=True)
    request_id = db.Column(db.String(64), nullable=True)
    outcome = db.Column(db.String(10), nullable=False, default='success')  # success | denied

    def to_dict(self):
        return {
            'id': self.id,
            'created_at': self.created_at.isoformat() if self.created_at else None,
            'actor_id': self.actor_id,
            'actor_email': self.actor_email,
            'action': self.action,
            'entity_type': self.entity_type,
            'entity_id': self.entity_id,
            'before': self.before,
            'after': self.after,
            'ip': self.ip,
            'request_id': self.request_id,
            'outcome': self.outcome,
        }
