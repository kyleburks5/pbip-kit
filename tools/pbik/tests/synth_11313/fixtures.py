"""The v1.13.13 made-up fixtures: joins across number types, and a calculated table whose key column has no type.
Everything here is invented: generic names (sales table, product table, store lookup), no real names, IDs, values or
sources.

    import fixtures as FX; FX.write(folder, "decimal_key") -> (script path, layout path)

Shapes:
- decimal_key: a decimal-number key on the fact table joins a whole-number key on the dimension (the engine matches
  them by value, so the real model loads);
- fixed_key: the same with a fixed-decimal key on the fact table;
- whole_on_many: a whole-number key on the fact table joins a decimal-number key on the dimension;
- untyped_calc_key: a calculated table's key column has no type in the script and joins a whole-number key.
"""
import json, pathlib, sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "synth_11311"))
from fixtures import Script, _layout  # noqa: E402  the v1.13.11 script writer


def _numbers(fact_key, dim_key):
    s = Script()
    s.table("Date Table", [("Date", "dateTime", []), ("Year", "int64", [])], lines=["dataCategory: Time"])
    s.table("Product Table", [("Product Key", dim_key, []), ("Product Name", "string", [])])
    s.table("Sales Table", [("Product Key", fact_key, []), ("Order Date", "dateTime", []), ("Amount", "decimal", [])],
            measures=[("Total Amount", "SUM ( 'Sales Table'[Amount] )")])
    s.rel("Sales Table", "Product Key", "Product Table", "Product Key")
    s.rel("Sales Table", "Order Date", "Date Table", "Date")
    lay = _layout([("cardVisual", {"Data": ["[Total Amount]"]}),
                   ("tableEx", {"Values": ["'Product Table'[Product Name]", "[Total Amount]"]}),
                   ("tableEx", {"Values": ["'Date Table'[Year]", "[Total Amount]"]})])
    return s.text(), lay


def decimal_key():
    return _numbers("double", "int64")


def fixed_key():
    return _numbers("decimal", "int64")


def whole_on_many():
    return _numbers("int64", "double")


def fixed_on_decimal():
    return _numbers("decimal", "double")


def untyped_calc_key():
    s = Script()
    s.table("Store Table", [("Store Key", "int64", []), ("Store Name", "string", [])])
    s.table("Sales Table", [("Store Key", "int64", []), ("Amount", "decimal", [])],
            measures=[("Total Amount", "SUM ( 'Sales Table'[Amount] )")])
    # the key column has no dataType line: its type is the type of the column it is taken from
    s.table("Store Pick", [("Store Key", None, []), ("Pick Label", None, [])],
            calc="SELECTCOLUMNS ( 'Store Table', \"Store Key\", 'Store Table'[Store Key], "
                 "\"Pick Label\", 'Store Table'[Store Name] )")
    s.rel("Sales Table", "Store Key", "Store Table", "Store Key")
    s.rel("Store Pick", "Store Key", "Store Table", "Store Key", "crossFilteringBehavior: bothDirections")
    lay = _layout([("cardVisual", {"Data": ["[Total Amount]"]}),
                   ("advancedSlicerVisual", {"Values": ["'Store Pick'[Pick Label]"]}),
                   ("tableEx", {"Values": ["'Store Table'[Store Name]", "[Total Amount]"]})])
    return s.text(), lay


SHAPES = {"decimal_key": decimal_key, "fixed_key": fixed_key, "whole_on_many": whole_on_many,
          "fixed_on_decimal": fixed_on_decimal, "untyped_calc_key": untyped_calc_key}


def write(folder, shape, text=None):
    folder = pathlib.Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    t, lay = SHAPES[shape]()
    f = folder / f"{shape}.tmdl"
    f.write_text(text if text is not None else t, encoding="utf-8")
    lp = folder / "layout.json"
    lp.write_text(json.dumps(lay, indent=1), encoding="utf-8")
    return f, lp
