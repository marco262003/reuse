"""
Check the ID template on a real card photo (read-only):

    python manage.py check_id_template path/to/card.jpg

Prints every line OCR reads, then the name parts and SR-code the sign-up form would be filled with.
"""
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from core import idscan
from core.logic import registration
from core.idscan import faces, mapping, preprocess


class Command(BaseCommand):
    help = "Show what OCR reads from an ID photo and what the sign-up form would be filled with."

    def add_arguments(self, parser):
        parser.add_argument("photo")

    def handle(self, *args, **options):
        path = Path(options["photo"])
        if not path.is_file():
            raise CommandError(f"{path} is not a file.")
        try:
            image = preprocess.load_image(path.read_bytes())
        except preprocess.UnreadableFile as exc:
            raise CommandError("That file isn't a JPG, PNG or PDF that can be read.") from exc
        try:  # turned upright by the ID portrait, exactly as sign-up does before reading
            image, _ = registration._find_portrait(image, idscan.face_provider())
        except faces.FaceEngineUnavailable:
            self.stdout.write(self.style.WARNING(
                "Face models are missing, so the photo is read as it is (sign-up turns it upright first)."))

        lines = idscan.ocr_provider().read(preprocess.prepare_for_ocr(image))
        self.stdout.write("Lines OCR read:")
        for line in lines:
            self.stdout.write(f"  {line.confidence:.2f}  {line.text}")

        found = mapping.map_fields(lines, idscan.id_template())
        self.stdout.write("\nThe form would be filled with:")
        for name, item in found.fields.items():
            self.stdout.write(f"  {name}: {item['value']}  (confidence {item['confidence']})")
        if not found.fields:
            self.stdout.write("  nothing")
        if found.name_low_confidence:
            self.stdout.write(self.style.WARNING("  The name split is a guess: the student is asked to check it."))
