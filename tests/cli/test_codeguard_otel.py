from codeguard.cli.codeguard_otel import CodeguardOtel


class TestCodeguardOtel:
    def test_environment_without_codeguard_variables_keeps_the_inherited_otel_variables(self):
        environment = {
            "OTEL_EXPORTER_OTLP_ENDPOINT": "https://agent.example",
            "OTEL_EXPORTER_OTLP_HEADERS": "Authorization=agent",
            "PATH": "/bin",
        }

        CodeguardOtel.from_environment(environment).apply_to(environment)

        assert environment == {
            "OTEL_EXPORTER_OTLP_ENDPOINT": "https://agent.example",
            "OTEL_EXPORTER_OTLP_HEADERS": "Authorization=agent",
            "PATH": "/bin",
        }

    def test_a_codeguard_variable_replaces_every_inherited_otel_variable(self):
        environment = {
            "OTEL_EXPORTER_OTLP_ENDPOINT": "https://agent.example",
            "OTEL_EXPORTER_OTLP_HEADERS": "Authorization=agent",
            "OTEL_SERVICE_NAME": "agent",
            "CODEGUARD_OTEL_EXPORTER_OTLP_ENDPOINT": "https://codeguard.example",
            "CODEGUARD_OTEL_EXPORTER_OTLP_HEADERS": "Authorization=codeguard",
            "PATH": "/bin",
        }

        CodeguardOtel.from_environment(environment).apply_to(environment)

        assert {name: value for name, value in environment.items() if name.startswith("OTEL_")} == {
            "OTEL_EXPORTER_OTLP_ENDPOINT": "https://codeguard.example",
            "OTEL_EXPORTER_OTLP_HEADERS": "Authorization=codeguard",
        }
        assert environment["PATH"] == "/bin"

    def test_none_exporters_turn_telemetry_off_without_the_inherited_endpoint(self):
        environment = {
            "OTEL_EXPORTER_OTLP_ENDPOINT": "https://agent.example",
            "CODEGUARD_OTEL_TRACES_EXPORTER": "none",
            "CODEGUARD_OTEL_METRICS_EXPORTER": "none",
            "CODEGUARD_OTEL_LOGS_EXPORTER": "none",
        }

        CodeguardOtel.from_environment(environment).apply_to(environment)

        assert {name: value for name, value in environment.items() if name.startswith("OTEL_")} == {
            "OTEL_TRACES_EXPORTER": "none",
            "OTEL_METRICS_EXPORTER": "none",
            "OTEL_LOGS_EXPORTER": "none",
        }
