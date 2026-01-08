from app.extensions import db
from app.models import Project

WORKSPACE_NAME = "ImageStudio"


def get_workspace() -> Project:
    project = Project.query.filter_by(name=WORKSPACE_NAME).first()
    if not project:
        project = Project(name=WORKSPACE_NAME)
        db.session.add(project)
        db.session.commit()
    return project
