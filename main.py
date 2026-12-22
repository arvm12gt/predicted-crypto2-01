"""Sandbox entrypoint: copy PREDICTED.json to /output/PREDICTED.json."""
import os
import shutil

SRC_CANDIDATES = ["/bot/PREDICTED.json", "PREDICTED.json",
                  os.path.join(os.path.dirname(os.path.abspath(__file__)),
                               "PREDICTED.json")]


def main():
    src = next(p for p in SRC_CANDIDATES if os.path.exists(p))
    os.makedirs("/output", exist_ok=True)
    shutil.copyfile(src, "/output/PREDICTED.json")
    print(f"copied {src} -> /output/PREDICTED.json "
          f"({os.path.getsize('/output/PREDICTED.json')} bytes)")


if __name__ == "__main__":
    main()
