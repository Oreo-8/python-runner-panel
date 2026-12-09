"""Keep the solids of multi-body STEP parts as separate GLB nodes for cascadio."""
from pathlib import Path

from OCP.collections import Sequence_TDF_Label
from OCP.IFSelect import IFSelect_RetDone
from OCP.STEPCAFControl import STEPCAFControl_Reader, STEPCAFControl_Writer
from OCP.TCollection import TCollection_ExtendedString
from OCP.TDocStd import TDocStd_Document
from OCP.TopAbs import TopAbs_COMPOUND, TopAbs_COMPSOLID, TopAbs_SOLID
from OCP.TopoDS import TopoDS_Iterator
from OCP.XCAFDoc import XCAFDoc_DocumentTool, XCAFDoc_Editor


def assembly_input(source: Path, work: Path) -> Path:
    document = TDocStd_Document(TCollection_ExtendedString("XmlXCAF"))
    reader = STEPCAFControl_Reader()
    if reader.ReadFile(str(source)) != IFSelect_RetDone or not reader.Transfer(document):
        return source
    tool = XCAFDoc_DocumentTool.ShapeTool_s(document.Main())
    labels = Sequence_TDF_Label()
    tool.GetShapes(labels)
    changed = False
    for i in range(1, labels.Length() + 1):
        label = labels.Value(i)
        if not tool.IsSimpleShape_s(label):
            continue
        shape = tool.GetShape_s(label)
        if shape.ShapeType() not in (TopAbs_COMPOUND, TopAbs_COMPSOLID):
            continue
        # Preserve each solid, including any internal shells. Never split a solid into faces.
        children = TopoDS_Iterator(shape)
        count = 0
        while children.More() and children.Value().ShapeType() == TopAbs_SOLID:
            count += 1
            children.Next()
        if count >= 2 and not children.More():
            changed |= XCAFDoc_Editor.Expand_s(document.Main(), label, False)
    if not changed:
        return source
    tool.UpdateAssemblies()
    target = work / "assembly.step"
    writer = STEPCAFControl_Writer()
    if not writer.Transfer(document) or writer.Write(str(target)) != IFSelect_RetDone:
        raise ValueError("Failed to preserve multi-body STEP structure")
    return target
