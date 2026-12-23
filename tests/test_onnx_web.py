"""``privymed.onnx.web``: int8 stored weights, fp32 arithmetic (E-024)."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import onnx
import onnxruntime as ort
import pytest
from onnx import TensorProto, helper, numpy_helper

from privymed.onnx.web import build


def _model(path: Path, with_table: bool = True) -> None:
    rng = np.random.default_rng(0)
    table = rng.normal(size=(400, 64)).astype(np.float32)
    weight = rng.normal(size=(64, 200)).astype(np.float32)
    nodes = [helper.make_node("MatMul", ["x", "weight"], ["logits"])]
    inits = [numpy_helper.from_array(weight, "weight")]
    if with_table:
        nodes.insert(0, helper.make_node("Gather", ["table", "ids"], ["x"]))
        inits.append(numpy_helper.from_array(table, "table"))
    inp = ("ids", TensorProto.INT64, ["n"]) if with_table else ("x", TensorProto.FLOAT, ["n", 64])
    graph = helper.make_graph(
        nodes, "g", [helper.make_tensor_value_info(*inp)],
        [helper.make_tensor_value_info("logits", TensorProto.FLOAT, ["n", 200])], inits,
    )  # fmt: skip
    opset = [helper.make_opsetid("", 17)]
    onnx.save(helper.make_model(graph, opset_imports=opset, ir_version=8), str(path))


def test_web_model_is_a_quarter_of_the_size_and_close_to_fp32(tmp_path: Path) -> None:
    fp32, web = tmp_path / "a.onnx", tmp_path / "b.onnx"
    _model(fp32)
    build(fp32, web)
    assert web.stat().st_size < 0.3 * fp32.stat().st_size
    ids = {"ids": np.arange(0, 400, 7)}
    a, b = (ort.InferenceSession(str(p)).run(None, ids)[0] for p in (fp32, web))
    assert np.abs(a - b).max() < 0.02 * np.abs(a).max()


def test_unexpected_model_is_refused(tmp_path: Path) -> None:
    _model(tmp_path / "a.onnx", with_table=False)
    with pytest.raises(ValueError, match="embedding table"):
        build(tmp_path / "a.onnx", tmp_path / "b.onnx")
