from backend.functions.api.handler import create_app

if __name__ == "__main__":
    create_app(demo=True).run(host="127.0.0.1", port=5000, threaded=False)
