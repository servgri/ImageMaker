from datetime import datetime, timezone

from app.extensions import db


def utcnow():
    return datetime.now(timezone.utc)


class Project(db.Model):
    __tablename__ = "projects"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(200), nullable=False)
    created_at = db.Column(db.DateTime, default=utcnow)
    updated_at = db.Column(db.DateTime, default=utcnow, onupdate=utcnow)

    generations = db.relationship("Generation", back_populates="project", cascade="all, delete-orphan")
    assets = db.relationship("Asset", back_populates="project", cascade="all, delete-orphan")


class Generation(db.Model):
    __tablename__ = "generations"

    id = db.Column(db.Integer, primary_key=True)
    project_id = db.Column(db.Integer, db.ForeignKey("projects.id"), nullable=False)
    mode = db.Column(db.String(50), nullable=False)
    prompt = db.Column(db.Text, default="")
    negative_prompt = db.Column(db.Text, default="")
    params = db.Column(db.JSON, default=dict)
    status = db.Column(db.String(20), default="pending")
    output_path = db.Column(db.String(500))
    preview_path = db.Column(db.String(500))
    is_favorite = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=utcnow)

    project = db.relationship("Project", back_populates="generations")
    job = db.relationship("Job", back_populates="generation", uselist=False, cascade="all, delete-orphan")


class Asset(db.Model):
    __tablename__ = "assets"

    id = db.Column(db.Integer, primary_key=True)
    project_id = db.Column(db.Integer, db.ForeignKey("projects.id"), nullable=False)
    name = db.Column(db.String(200), nullable=False)
    file_path = db.Column(db.String(500), nullable=False)
    asset_type = db.Column(db.String(50), nullable=False)
    is_ingredient = db.Column(db.Boolean, default=False)
    meta = db.Column(db.JSON, default=dict)
    created_at = db.Column(db.DateTime, default=utcnow)

    project = db.relationship("Project", back_populates="assets")


class Job(db.Model):
    __tablename__ = "jobs"

    id = db.Column(db.Integer, primary_key=True)
    generation_id = db.Column(db.Integer, db.ForeignKey("generations.id"), nullable=False)
    task_type = db.Column(db.String(50), nullable=False)
    status = db.Column(db.String(20), default="queued")
    progress = db.Column(db.Float, default=0.0)
    message = db.Column(db.String(500), default="")
    error = db.Column(db.Text)
    created_at = db.Column(db.DateTime, default=utcnow)
    finished_at = db.Column(db.DateTime)

    generation = db.relationship("Generation", back_populates="job")
