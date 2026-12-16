from __future__ import annotations

from prompts import CONSULTA_SYSTEM, MAX_HISTORY, build_consulta_prompt


def test_consulta_system_prompt() -> None:
    for word in ("Chile", "urgencia", "pediatría", "gineco-obstetricia", "MINSAL", "DATOS del caso"):
        assert word in CONSULTA_SYSTEM


def test_build_consulta_prompt_structure() -> None:
    history = [{"pregunta": "¿Diferenciales?", "respuesta": "Apendicitis, EPI."}]
    prompt = build_consulta_prompt("caso_1.md", "# Caso\nDolor FID", history, "¿Qué examen pido?")
    assert prompt.index("<caso>") < prompt.index("<consultas_previas>") < prompt.index("<pregunta>")
    assert "Archivo: caso_1.md" in prompt and "Dolor FID" in prompt
    assert "Pregunta: ¿Diferenciales?" in prompt and "Respuesta: Apendicitis, EPI." in prompt
    assert prompt.rstrip().endswith("¿Qué examen pido?\n</pregunta>")


def test_build_consulta_prompt_without_history() -> None:
    prompt = build_consulta_prompt("c.md", "texto", [], "pregunta")
    assert "<consultas_previas>" not in prompt


def test_history_is_limited_to_most_recent() -> None:
    history = [{"pregunta": f"P{i}", "respuesta": f"R{i}"} for i in range(MAX_HISTORY + 5)]
    prompt = build_consulta_prompt("c.md", "t", history, "q")
    assert "Pregunta: P4\n" not in prompt and "Pregunta: P5\n" in prompt and f"P{MAX_HISTORY + 4}" in prompt
