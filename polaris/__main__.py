import argparse
import os
from pathlib import Path

import uvicorn

from .engine import Polaris
from .web import create_app


def main():
    parser = argparse.ArgumentParser(description="北极星 · 本机演练")
    parser.add_argument("--port", type=int, default=8716)
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=Path(os.environ.get("LOCALAPPDATA", Path.home())) / "Polaris" / "simulation",
    )
    actions = parser.add_mutually_exclusive_group()
    actions.add_argument("--restore", type=Path, help="恢复到未使用的 --data-dir 并退出")
    actions.add_argument("--stop", action="store_true", help="请求关闭该目录的本地演练服务")
    args = parser.parse_args()
    if args.stop:
        if not (args.data_dir / "instance.sqlite3").is_file():
            parser.error("找不到该目录的运行记录")
        (args.data_dir / "stop.request").touch()
        print("已提交本机停止请求")
        return
    if args.restore:
        Polaris.restore(args.restore, args.data_dir)
        print("恢复成功，保持暂停", args.data_dir)
        return
    print("本地演练数据", args.data_dir, flush=True)

    def shutdown():
        server.should_exit = True

    server = uvicorn.Server(
        uvicorn.Config(
            create_app(args.data_dir, shutdown),
            host="127.0.0.1",
            port=args.port,
            access_log=False,
            proxy_headers=False,
        )
    )
    server.run()


if __name__ == "__main__":
    main()
