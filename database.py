from flask_sqlalchemy import SQLAlchemy

# Initialize the SQLAlchemy database instance
# This is separated to prevent circular imports with models and app
db = SQLAlchemy()
