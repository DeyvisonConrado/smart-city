import os

from config.config import create_app

if __name__ == '__main__':
    app = create_app()
    # RS18: modo debug (console interativo do Werkzeug) só com FLASK_DEBUG=1, nunca fixo.
    app.run(debug=os.getenv('FLASK_DEBUG') == '1', host='0.0.0.0', port=5000)
