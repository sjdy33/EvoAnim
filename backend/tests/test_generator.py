from evoanim.agents.chat import ChatEndpoint
from evoanim.generator import MockGenerator, QwenGenerator
from evoanim.validator import parse_scene


def test_mock_generator_is_labeled_and_produces_valid_scene():
    mock = MockGenerator()
    generated = mock.generate("a pelican", "base", "skill", 21)
    assert generated.source == "mock"
    assert parse_scene(generated.raw).canvas.duration_frames == 192


def test_qwen_uses_combined_prompts_and_carries_repair(monkeypatch):
    def complete(self, messages, **options):
        assert self.model == "test-qwen"
        assert messages[0]["content"] == "base\n\ncurrent skill"
        assert "diagnosis" in messages[1]["content"]
        assert '"$defs"' not in messages[1]["content"]
        assert options["seed"] == 7
        assert options["response_format"]["type"] == "json_object"
        assert options["response_format"]["schema"]["required"] == [
            "version", "canvas", "entities", "constraints", "motions", "camera",
        ]
        return MockGenerator().generate("", "", "", 7).raw

    monkeypatch.setattr(ChatEndpoint, "complete", complete)
    generator = QwenGenerator({"url": "http://localhost:8080/v1/chat/completions",
                               "model": "test-qwen", "timeout_seconds": 1,
                               "context_length": 16384, "max_tokens": 4096, "temperature": 0})
    result = generator.generate("task", "base", "current skill", 7, "diagnosis")
    assert result.source == "qwen"
    assert parse_scene(result.raw).canvas.width == 1280
