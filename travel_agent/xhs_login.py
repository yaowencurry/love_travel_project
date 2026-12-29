"""独立扫码子进程。CLI 写入调用方指定的私有 HOME，stdout 只传临时图片和完成标记。"""
import base64
import struct
import zlib


def show(url: str) -> bool:
    """用 CLI 自带二维码依赖产生像素矩阵。输出灰度 PNG，无外链、脚本或原始登录地址。"""
    import qrcode
    qr = qrcode.QRCode(border=4)
    qr.add_data(url)
    qr.make(fit=True)
    grid = qr.get_matrix()
    width = len(grid) * 5

    def chunk(kind: bytes, body: bytes) -> bytes:
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))

    pixels = b"".join((b"\x00" + bytes(0 if dot else 255 for dot in row for _ in range(5))) * 5 for row in grid)
    png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, width, 8, 0, 0, 0, 0))
    png += chunk(b"IDAT", zlib.compress(pixels)) + chunk(b"IEND", b"")
    print(base64.b64encode(png).decode(), flush=True)
    return True


if __name__ == "__main__":
    import xhs_cli.qr_login as login

    # 仅修改此临时进程中的显示回调，不在并发服务进程内共享用户或扫码内容。
    login._display_qr_in_terminal = show
    if login.qrcode_login(on_status=lambda _: None, timeout_s=105):
        print("connected", flush=True)
