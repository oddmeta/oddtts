from flask import Flask
from flask_cors import CORS
from flask_sock import Sock

from .router.front import bp as bp_front
from .router.api import bp_api, load_voices

flask_app = Flask(__name__)
# 显式配置 CORS：允许所有来源、方法、请求头，确保 OPTIONS 预检和 404/500 等错误响应也能正常跨域
CORS(flask_app, origins="*", methods=["GET", "POST", "PUT", "DELETE", "OPTIONS", "HEAD"], allow_headers="*", supports_credentials=False)

# 增大 WebSocket 接收缓冲区，避免长文本消息接收不完整
# ping_interval=25：长文本合成耗时久，期间无数据传输时自动发心跳保活，防止中间件/防火墙断开连接
flask_app.config['SOCK_SERVER_OPTIONS'] = {
    'receive_bytes': 65536,
    'ping_interval': 25,
}

flask_app.register_blueprint(bp_api)
flask_app.register_blueprint(bp_front)

sock = Sock(flask_app)

# =============================================================================
# 修复 simple_websocket 大消息发送问题
# =============================================================================
# simple_websocket 内部多处直接调用 sock.send() 发送数据（Base.send、
# _thread 中的 Ping、_handle_events 中的响应帧等）。对于大消息（几 MB
# 的音频二进制帧），sock.send() 可能只发送部分数据，导致浏览器收到截断
# 的 WebSocket 帧头，报 "Invalid frame header"。
# 这里用包装类将 socket 的 send 代理为 sendall，覆盖所有调用路径。
# =============================================================================
import simple_websocket.ws as _sws

class _SocketSendallWrapper:
    """包装 socket，将 send 代理为 sendall，避免大消息部分发送。"""
    def __init__(self, sock):
        object.__setattr__(self, '_sock', sock)

    def __getattr__(self, name):
        return getattr(self._sock, name)

    def send(self, data):
        return self._sock.sendall(data)

_original_base_init = _sws.Base.__init__

def _patched_base_init(self, sock, *args, **kwargs):
    _original_base_init(self, sock, *args, **kwargs)
    # 将 self.sock 替换为包装类，使所有 send 调用都走 sendall
    if self.sock is not None:
        self.sock = _SocketSendallWrapper(self.sock)

_sws.Base.__init__ = _patched_base_init

# 注册 WebSocket 路由（避免循环导入，放在 sock 创建之后）
from .router.api import websocket_speech
sock.route('/v1/audio/speech/ws')(websocket_speech)

load_voices()