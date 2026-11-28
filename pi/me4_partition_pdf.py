from pathlib import Path
import argparse
from base64 import b64decode
from collections import defaultdict
from io import BytesIO

from PIL import Image
from unstructured.partition.pdf import partition_pdf


def export_pages(source, output, prefix, digits):
    elements = partition_pdf(
        filename=str(source), strategy="hi_res", languages=["eng"],
        infer_table_structure=True, extract_image_block_types=["Image", "Table"],
        extract_image_block_to_payload=True,
    )
    by_page = defaultdict(list)
    for element in elements:
        number = element.metadata.page_number
        if number is not None:
            by_page[number].append(element)
    for number, page in sorted(by_page.items()):
        stem = f"{prefix}-{number:0{digits}d}"
        lines = []
        for index, element in enumerate(page, 1):
            metadata = element.metadata
            text = getattr(metadata, "text_as_html", None) or str(element)
            if text.strip():
                lines.append(text)
            if image := getattr(metadata, "image_base64", None):
                with Image.open(BytesIO(b64decode(image))) as crop:
                    crop.save(output / f"{stem}-crop-{index}.png")
        (output / f"{stem}.md").write_text("\n\n".join(lines), encoding="utf-8")
    print(f"{prefix}: {len(by_page)} pages, {len(elements)} elements", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("prefix")
    parser.add_argument("digits", type=int)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    export_pages(args.source, args.output, args.prefix, args.digits)
