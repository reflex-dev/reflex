"""Images and code samples of documentation pages."""

from pathlib import Path

import pytest
from PIL import ExifTags, Image
from reflex_site_shared.components.blocks.code import code_block, doccmdoutput
from reflex_site_shared.components.blocks.headings import doc_image

import reflex as rx


@pytest.fixture
def assets(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """The assets folder of an app that is the working directory.

    Args:
        tmp_path: The folder of the app.
        monkeypatch: Changes the working directory.

    Returns:
        The empty folder.
    """
    monkeypatch.chdir(tmp_path)
    folder = tmp_path / "assets"
    folder.mkdir()
    return folder


@pytest.mark.parametrize("suffix", ["jpg", "png", "webp"])
def test_image_size_follows_the_orientation(assets: Path, suffix: str):
    """A photo stored sideways reserves the space it is shown in."""
    exif = Image.Exif()
    exif[ExifTags.Base.Orientation] = 6
    image = Image.new("RGB", (40, 30))
    image.save(assets / f"plain.{suffix}")
    image.save(assets / f"turned.{suffix}", exif=exif)

    plain, turned = (doc_image(f"/{name}.{suffix}") for name in ("plain", "turned"))
    assert plain.custom_attrs == {"width": 40, "height": 30}
    assert turned.custom_attrs == {"width": 30, "height": 40}


@pytest.mark.parametrize(
    ("src", "attrs"),
    [
        ("/shot.png?v=2", {"width": 40, "height": 30}),
        ("//cdn.example/shot.png", {}),
        ("https://cdn.example/shot.png", {}),
        ("https://[cdn]/shot.png", {}),
        ("//[cdn]/shot.png", {}),
        ("/broken.png?v=2", {}),
    ],
)
def test_only_readable_local_images_reserve_their_space(
    assets: Path, src: str, attrs: dict[str, int]
):
    """A damaged file or an image on another host is shown without a size."""
    Image.new("RGB", (40, 30)).save(assets / "shot.png")
    (assets / "broken.png").write_bytes(b"not an image")
    assert doc_image(src).custom_attrs == attrs


def test_an_oversized_image_has_no_size(assets: Path, monkeypatch: pytest.MonkeyPatch):
    """Pillow refuses an image of too many pixels with an error of its own."""
    Image.new("RGB", (40, 30)).save(assets / "shot.png")
    monkeypatch.setattr(Image, "MAX_IMAGE_PIXELS", 100)
    assert doc_image("/shot.png").custom_attrs == {}


def test_a_language_alias_has_the_styles_of_the_language():
    """Styles select a sample by its full language name."""
    assert str(code_block("x = 1", "py")) == str(code_block("x = 1", "python"))


def test_command_samples_place_their_copy_button():
    """The copy button is styled inside a code-block container."""
    command, output = doccmdoutput("reflex run", "Running").children
    assert isinstance(command, rx.Component)
    assert isinstance(output, rx.Component)
    assert command.class_name == "code-block"
    assert output.class_name is None
