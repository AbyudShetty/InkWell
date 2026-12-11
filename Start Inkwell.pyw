"""Open Inkwell with Windows' console-free Python interpreter."""

from ctypes import windll


if __name__ == "__main__":
    try:
        from server import main

        main(windowless=True)
    except ImportError as error:
        windll.user32.MessageBoxW(
            None,
            f"{error}\n\nFrom the InkWell folder, run:\npython -m pip install -r requirements.txt",
            "InkWell could not start",
            0x10,
        )
    except Exception as error:
        windll.user32.MessageBoxW(None, str(error), "InkWell could not start", 0x10)
