import asyncio
from aiohttp import web
from config.logger import setup_logging
from core.api.ota_handler import OTAHandler
from core.api.vision_handler import VisionHandler
from core.api.dashboard_handler import DashboardHandler

TAG = __name__


class SimpleHttpServer:
    def __init__(self, config: dict):
        self.config = config
        self.logger = setup_logging()
        self.ota_handler = OTAHandler(config)
        self.vision_handler = VisionHandler(config)
        self.dashboard_handler = DashboardHandler(config)

    def _get_websocket_url(self, local_ip: str, port: int) -> str:
        """获取websocket地址

        Args:
            local_ip: 本地IP地址
            port: 端口号

        Returns:
            str: websocket地址
        """
        server_config = self.config["server"]
        websocket_config = server_config.get("websocket")

        if websocket_config and "你" not in websocket_config:
            return websocket_config
        else:
            return f"ws://{local_ip}:{port}/xiaozhi/v1/"

    async def start(self):
        try:
            server_config = self.config["server"]
            read_config_from_api = self.config.get("read_config_from_api", False)
            host = server_config.get("ip", "0.0.0.0")
            port = int(server_config.get("http_port", 8003))

            if port:
                app = web.Application()

                if read_config_from_api:
                    from core.api.shared_mcp_handler import SharedMcpHandler

                    app.router.add_get('/internal/shared-mcp/catalog', SharedMcpHandler(self.config).get,
                                       allow_head=False)
                else:
                    # 如果没有开启智控台，只是单模块运行，就需要再添加简单OTA接口，用于下发websocket接口
                    app.add_routes(
                        [
                            web.get("/xiaozhi/ota/", self.ota_handler.handle_get),
                            web.post("/xiaozhi/ota/", self.ota_handler.handle_post),
                            web.options(
                                "/xiaozhi/ota/", self.ota_handler.handle_options
                            ),
                            # 下载接口，仅提供 data/bin/*.bin 下载
                            web.get(
                                "/xiaozhi/ota/download/{filename}",
                                self.ota_handler.handle_download,
                            ),
                            web.options(
                                "/xiaozhi/ota/download/{filename}",
                                self.ota_handler.handle_options,
                            ),
                        ]
                    )
                # 添加路由
                async def handle_face(request):
                    import os
                    fname = os.path.basename(request.match_info["filename"])
                    face_path = os.path.join(
                        os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                        "data",
                        "faces",
                        fname,
                    )
                    if not os.path.isfile(face_path):
                        return web.Response(status=404, text="Face not found")
                    return web.FileResponse(face_path)

                async def handle_weather_icon(request):
                    import os
                    fname = os.path.basename(request.match_info["filename"])
                    icon_path = os.path.join(
                        os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                        "data",
                        "weather_icons",
                        fname,
                    )
                    if not os.path.isfile(icon_path):
                        return web.Response(status=404, text="Icon not found")
                    return web.FileResponse(icon_path)

                async def handle_image(request):
                    import os
                    fname = os.path.basename(request.match_info["filename"])
                    img_path = os.path.join(
                        os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                        "data",
                        "images",
                        fname,
                    )
                    if not os.path.isfile(img_path):
                        return web.Response(status=404, text="Image not found")
                    return web.FileResponse(img_path)

                app.add_routes(
                    [
                        web.get("/", self.dashboard_handler.handle_index),
                        web.get("/dashboard", self.dashboard_handler.handle_index),
                        web.get("/api/dashboard/state", self.dashboard_handler.handle_state),
                        web.get("/api/dashboard/telemetry", self.dashboard_handler.handle_telemetry),
                        web.get("/api/dashboard/rates", self.dashboard_handler.handle_rates),
                        web.get("/api/dashboard/globe", self.dashboard_handler.handle_globe),
                        web.post("/api/dashboard/music", self.dashboard_handler.handle_music),
                        web.post("/api/dashboard/media", self.dashboard_handler.handle_media),
                        web.post("/api/dashboard/personality", self.dashboard_handler.handle_personality),
                        web.post("/api/dashboard/vision", self.dashboard_handler.handle_vision),
                        web.post("/api/droid/send", self.dashboard_handler.handle_droid_send),
                        web.post("/api/droid/receive", self.dashboard_handler.handle_droid_receive),
                        web.post("/api/dashboard/control", self.dashboard_handler.handle_control),
                        web.post("/api/dashboard/emotion", self.dashboard_handler.handle_emotion),
                        web.post("/api/dashboard/alarm", self.dashboard_handler.handle_add_alarm),
                        web.delete("/api/dashboard/alarm/{id}", self.dashboard_handler.handle_del_alarm),
                        web.post("/api/dashboard/task", self.dashboard_handler.handle_add_task),
                        web.post("/api/dashboard/task/{id}", self.dashboard_handler.handle_task_action),
                        web.post("/api/dashboard/note", self.dashboard_handler.handle_add_note),
                        web.delete("/api/dashboard/note/{id}", self.dashboard_handler.handle_del_note),
                        web.get("/api/dashboard/weather", self.dashboard_handler.handle_weather),
                        web.post("/api/dashboard/weather/show", self.dashboard_handler.handle_weather_show),
                        web.get("/api/dashboard/config", self.dashboard_handler.handle_get_config),
                        web.post("/api/dashboard/config", self.dashboard_handler.handle_save_config),
                        web.post("/api/dashboard/simulate/chat", self.dashboard_handler.handle_simulate_chat),
                        web.get("/api/dashboard/simulate/tts", self.dashboard_handler.handle_simulate_tts),
                        web.post("/api/dashboard/stt", self.dashboard_handler.handle_stt),
                        web.get("/api/dashboard/logs", self.dashboard_handler.handle_logs),
                        web.post("/api/dashboard/watch", self.dashboard_handler.handle_watch_card),
                        web.get("/xiaozhi/faces/{filename}", handle_face),
                        web.get("/xiaozhi/weather_icons/{filename}", handle_weather_icon),
                        web.get("/xiaozhi/images/{filename}", handle_image),
                        web.get("/mcp/vision/explain", self.vision_handler.handle_get),
                        web.post(
                            "/mcp/vision/explain", self.vision_handler.handle_post
                        ),
                        web.options(
                            "/mcp/vision/explain", self.vision_handler.handle_options
                        ),
                    ]
                )

                # 运行服务
                runner = web.AppRunner(app)
                await runner.setup()
                site = web.TCPSite(runner, host, port)
                await site.start()

                # Anunciar xiaozhi-server.local por mDNS (asíncrono para no bloquear el event loop)
                try:
                    import socket
                    from zeroconf import ServiceInfo
                    from zeroconf.asyncio import AsyncZeroconf
                    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
                    s.connect(("8.8.8.8", 80))
                    local_ip = s.getsockname()[0]
                    s.close()
                    azc = AsyncZeroconf()
                    info = ServiceInfo(
                        "_http._tcp.local.",
                        "xiaozhi-server._http._tcp.local.",
                        addresses=[socket.inet_aton(local_ip)],
                        port=port,
                        server="xiaozhi-server.local.",
                    )
                    await azc.async_register_service(info)
                    self.logger.bind(tag=TAG).info(f"mDNS activo: http://xiaozhi-server.local:{port}/dashboard ({local_ip})")
                except Exception as mdns_err:
                    self.logger.bind(tag=TAG).warning(f"mDNS no disponible: {type(mdns_err).__name__}: {mdns_err}")

                # 保持服务运行
                while True:
                    await asyncio.sleep(3600)  # 每隔 1 小时检查一次
        except Exception as e:
            self.logger.bind(tag=TAG).error(f"HTTP服务器启动失败: {e}")
            import traceback

            self.logger.bind(tag=TAG).error(f"错误堆栈: {traceback.format_exc()}")
            raise
