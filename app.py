"""
app.py
Starts the Flask web server.  Run with:  python app.py
Then open http://127.0.0.1:5000
"""
from flask import Flask, render_template, jsonify

from config import Config, ensure_directories
from routes.generation_routes import bp as generation_bp
from routes.video_routes import bp as video_bp
from routes.youtube_routes import bp as youtube_bp


def create_app():
    ensure_directories()
    app = Flask(__name__)
    app.config.from_object(Config)
    app.register_blueprint(generation_bp)
    app.register_blueprint(video_bp)
    app.register_blueprint(youtube_bp)

    @app.get("/")
    def index():
        return render_template("index.html")

    @app.errorhandler(404)
    def not_found(_):
        return jsonify({"ok": False, "error": {"message": "Not found."}}), 404

    @app.errorhandler(413)
    def too_large(_):
        return jsonify({"ok": False, "error": {"message": "Request too large."}}), 413

    @app.errorhandler(500)
    def server_error(_):
        return jsonify({"ok": False, "error": {"message": "Internal server error."}}), 500

    return app


app = create_app()

if __name__ == "__main__":
    # threaded=True lets the dashboard poll progress while a video renders.
    # debug is off on purpose: the auto-reloader would restart the server mid-render.
    app.run(host="127.0.0.1", port=5000, debug=False, threaded=True)
