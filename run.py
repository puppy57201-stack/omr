"""프로그램 시작. 시작.bat이 이 파일을 실행한다.

옵션: --no-browser (브라우저 자동 열기 끔), --port 번호, --data 폴더 (다른 폴더에 데이터 저장, 시험용)
"""
import os
import socket
import sys
import threading
import webbrowser


def _arg(name):
    if name in sys.argv:
        i = sys.argv.index(name)
        if i + 1 < len(sys.argv):
            return sys.argv[i + 1]
    return None


def main():
    data = _arg("--data")
    if data:  # omr 모듈을 불러오기 전에 정해야 한다
        os.makedirs(data, exist_ok=True)
        os.environ["OMR_DATA_DIR"] = os.path.join(data, "data")
        os.environ["OMR_CONFIG"] = os.path.join(data, "config.json")

    import logging

    from werkzeug.serving import make_server

    logging.getLogger("werkzeug").setLevel(logging.ERROR)  # 요청 기록으로 창이 어지러워지지 않게

    from omr.server import create_app, lan_ips

    app = create_app()
    cfg = app.omr_cfg
    port = int(_arg("--port") or cfg["port"])
    cfg["port"] = port
    with socket.socket() as probe:  # 윈도우에서는 같은 포트로 두 번 켜도 오류가 나지 않아 먼저 확인한다
        probe.settimeout(1)
        if probe.connect_ex(("127.0.0.1", port)) == 0:
            print(f"\n이미 켜져 있습니다. 먼저 켠 검은 창을 그대로 쓰세요. (http://localhost:{port})")
            if "--no-browser" not in sys.argv:
                webbrowser.open(f"http://localhost:{port}")
            return 1
    try:
        server = make_server("0.0.0.0", port, app, threaded=True)
    except OSError:
        print(f"\n{port}번 포트를 이미 다른 프로그램이 쓰고 있습니다. 이미 켜져 있는 창이 없는지 확인하세요.")
        return 1
    print("=" * 56)
    print(" 모의고사 채점 프로그램이 켜졌습니다. 이 창을 닫으면 꺼집니다.")
    print(f"  이 PC에서 보기      : http://localhost:{port}")
    for ip in lan_ips():
        print(f"  휴대폰에서 접속     : http://{ip}:{port}")
    print(f"  휴대폰 접속 번호    : {cfg['pin']}")
    print("=" * 56, flush=True)
    if "--no-browser" not in sys.argv:
        threading.Timer(1.0, lambda: webbrowser.open(f"http://localhost:{port}")).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
