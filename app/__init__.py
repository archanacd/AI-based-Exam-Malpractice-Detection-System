from flask import Flask, render_template
from config import Config
from app.database import close_db, init_db
from app.routes.auth import auth_bp
from app.routes.student import student_bp
from app.routes.admin import admin_bp
from app.routes.proctoring import proctoring_bp


def create_app(config_class=Config):
    """Application factory for the AI-Based Online Examination Malpractice Detection System."""
    app = Flask(__name__)
    app.config.from_object(config_class)

    app.teardown_appcontext(close_db)

    app.register_blueprint(auth_bp)
    app.register_blueprint(student_bp)
    app.register_blueprint(admin_bp)
    app.register_blueprint(proctoring_bp)

    @app.errorhandler(404)
    def not_found(error):
        return render_template("error.html", code=404, message="Page not found."), 404

    @app.errorhandler(500)
    def internal_error(error):
        return render_template("error.html", code=500, message="An internal server error occurred."), 500

    with app.app_context():
        init_db()

    return app
