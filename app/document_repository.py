"""Local document metadata and lifecycle state."""
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import Column, Integer, MetaData, String, Table, create_engine, select, update


class DocumentRepository:
    def __init__(self, database_path: Path):
        database_path.parent.mkdir(parents=True, exist_ok=True)
        self.engine = create_engine(f"sqlite:///{database_path}", connect_args={"timeout": 30})
        metadata = MetaData()
        self.documents = Table(
            "documents", metadata,
            Column("document_id", String, primary_key=True),
            Column("filename", String, nullable=False),
            Column("stored_name", String, nullable=False),
            Column("status", String, nullable=False),
            Column("pages", Integer),
            Column("chunks", Integer),
            Column("created_at", String, nullable=False),
        )
        metadata.create_all(self.engine)

    def create(self, document_id, filename, stored_name):
        with self.engine.begin() as connection:
            connection.execute(self.documents.insert().values(
                document_id=document_id, filename=filename, stored_name=stored_name,
                status="processing", created_at=datetime.now(timezone.utc).isoformat()
            ))

    def set_status(self, document_id, status, **fields):
        with self.engine.begin() as connection:
            connection.execute(update(self.documents).where(
                self.documents.c.document_id == document_id
            ).values(status=status, **fields))

    def begin_delete(self, document_id):
        with self.engine.begin() as connection:
            result = connection.execute(update(self.documents).where(
                self.documents.c.document_id == document_id,
                self.documents.c.status.in_(("ready", "cleanup_required", "deleting")),
            ).values(status="deleting"))
            return result.rowcount == 1

    def get(self, document_id):
        with self.engine.connect() as connection:
            row = connection.execute(select(self.documents).where(
                self.documents.c.document_id == document_id
            )).mappings().first()
            return dict(row) if row else None

    def list_all(self):
        with self.engine.connect() as connection:
            return [dict(row) for row in connection.execute(select(self.documents)).mappings()]

    def remove(self, document_id):
        with self.engine.begin() as connection:
            connection.execute(self.documents.delete().where(
                self.documents.c.document_id == document_id
            ))
