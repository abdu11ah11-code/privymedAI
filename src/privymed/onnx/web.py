"""Build ``model.web.onnx``, the small copy of model v2.0 that the in-browser demo runs.

Usage: uv run python -m privymed.onnx.web [--model-dir models/onnx/openmed_small_v2_s42]

Dynamic int8 (E-022) rounds the *activations* too, which cost v2.0 too much accuracy. Here
only the stored weights are int8 and all arithmetic stays fp32:

- the word-embedding table (393 of 566 MB) is int8 with one scale per row; only the rows a
  text uses are converted back;
- every large MatMul weight is int8 with one scale per output column; ONNX Runtime converts
  them back once, when it loads the model.

Nothing depends on the rest of the batch, so the variant is batch-invariant like fp32.
Writes the model and ``privymed_web_record.json`` (sizes and SHA-256) next to the fp32 file.
"""

from __future__ import annotations

import argparse
import json
from collections.abc import Sequence
from pathlib import Path

import numpy as np

from privymed.config import find_repo_root
from privymed.onnx.export import _sha256

MIN_VALUES = 10_000  # smaller tensors (layer norms, biases, the 39-label head) stay fp32


def _int8(weights: np.ndarray, axis: int) -> tuple[np.ndarray, np.ndarray]:
    """Symmetric int8 values and their scales, one scale per slice along the other axis."""
    scale = np.abs(weights).max(axis=axis, keepdims=True).astype(np.float32) / 127
    scale[scale == 0] = 1
    return np.rint(weights / scale).astype(np.int8), scale


def build(fp32: Path, out: Path) -> None:
    """Write ``out``: ``fp32`` with int8-stored embedding and MatMul weights (see above).

    Raises ValueError if the graph has no MatMul weights or no embedding table to convert.
    """
    import onnx
    from onnx import TensorProto, helper, numpy_helper

    model = onnx.load(str(fp32))
    graph = model.graph
    weights = {i.name: i for i in graph.initializer}
    uses: dict[str, list[onnx.NodeProto]] = {}
    for node in graph.node:
        for name in node.input:
            uses.setdefault(name, []).append(node)

    before: list[onnx.NodeProto] = []  # weight conversions, run once at load
    lookups: dict[str, list[onnx.NodeProto]] = {}  # embedding node output -> its replacement
    for name, init in weights.items():
        if init.data_type != TensorProto.FLOAT or len(init.dims) != 2:
            continue
        if np.prod(init.dims) < MIN_VALUES:
            continue
        nodes = uses.get(name, [])
        # Identity: the exporter shares one attention weight between two MatMuls this way
        is_weight = all(
            n.op_type == "Identity" or (n.op_type == "MatMul" and n.input[1] == name) for n in nodes
        )
        is_table = [n.op_type for n in nodes] == ["Gather"] and nodes[0].input[0] == name
        if not nodes or not (is_weight or is_table):
            continue
        quantised, scale = _int8(numpy_helper.to_array(init), axis=1 if is_table else 0)
        q, s = f"{name}.int8", f"{name}.scale"
        if is_table:
            node = nodes[0]
            ids, result = node.input[1], node.output[0]
            lookups[result] = [
                helper.make_node("Gather", [q, ids], [f"{result}.q"], axis=0),
                helper.make_node("Cast", [f"{result}.q"], [f"{result}.f"], to=TensorProto.FLOAT),
                helper.make_node("Gather", [s, ids], [f"{result}.s"], axis=0),
                helper.make_node("Mul", [f"{result}.f", f"{result}.s"], [result]),
            ]
        else:
            before += [
                helper.make_node("Cast", [q], [f"{name}.f"], to=TensorProto.FLOAT),
                helper.make_node("Mul", [f"{name}.f", s], [name]),
            ]
        graph.initializer.remove(init)
        graph.initializer.extend(
            [numpy_helper.from_array(quantised, q), numpy_helper.from_array(scale, s)]
        )
    if not before or not lookups:
        raise ValueError(f"{fp32.name}: expected MatMul weights and an embedding table")
    rest = [new for n in graph.node for new in lookups.get(n.output[0], [n])]
    del graph.node[:]
    graph.node.extend(before + rest)
    onnx.checker.check_model(model)
    onnx.save(model, str(out))


def main(argv: Sequence[str] | None = None) -> None:
    """Build ``model.web.onnx`` in ``--model-dir`` and write its size and hash record."""
    parser = argparse.ArgumentParser(description="Build the in-browser copy of model v2.0.")
    parser.add_argument("--model-dir", type=Path, default=Path("models/onnx/openmed_small_v2_s42"))
    args = parser.parse_args(argv)
    folder: Path = find_repo_root() / args.model_dir
    fp32, out = folder / "model.fp32.onnx", folder / "model.web.onnx"
    build(fp32, out)
    record = {
        "method": "int8 stored weights (per row / per output column), fp32 arithmetic",
        "source": {"file": fp32.name, "sha256": _sha256(fp32)},
        "files": {out.name: {"bytes": out.stat().st_size, "sha256": _sha256(out)}},
    }
    (folder / "privymed_web_record.json").write_text(
        json.dumps(record, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    print(json.dumps(record["files"]))


if __name__ == "__main__":
    main()
