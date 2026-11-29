from fsuae.servicecontainer import ServiceContainer


class AmigaContext:
    # FIXME: Disallow looking up via instance later! Instance must be propgated instead.
    _instance: "AmigaContext"

    @classmethod
    def instance(cls) -> "AmigaContext":
        return cls._instance

    def __init__(self, services: ServiceContainer):
        # The devices chosen for the ports
        self.port_devices = services.uae_config.port_devices

        # Actual ports - and what devices are actually inserted into ports
        self.ports = services.input_ports.ports
