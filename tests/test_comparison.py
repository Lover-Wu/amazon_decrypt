import unittest
from threading import Lock
from unittest.mock import Mock, patch
from amazon_competitor.business import Business
from amazon_competitor.channels import normalize
from amazon_competitor.sourcing import image_allowed

IMAGES = ["https://i.ebayimg.com/images/g/foo/s-l300.jpg",
          "https://i5.walmartimages.com/asr/abc.jpeg"]

class ComparisonTests(unittest.TestCase):
    def test_public_images_and_codes(self):
        item = normalize("Walmart", dict(
            url="https://www.walmart.com/ip/Test/10001", title="Speaker",
            image=IMAGES[1], brand="Example",
            raw="Price $20.00\nUPC: 012345678905\nModel: ZX-42"), "36003")
        self.assertEqual(item["image"], IMAGES[1])
        self.assertEqual(item["facts"], {"code":"012345678905", "model":"ZX-42"})
        self.assertEqual(item["brand"], "Example")
        for url in ["http://i.ebayimg.com/images/a", "https://i.ebayimg.com.example.org/images/a",
                    "https://i5.walmartimages.com@localhost/asr/file.jpg"]:
            self.assertFalse(image_allowed(url))

    @patch("amazon_competitor.procurement.vision")
    def test_vision_checks_both_images_and_releases_lock(self, vision):
        from unittest.mock import MagicMock
        service = Mock(analysis_lock=Lock())
        b = Business(MagicMock(), service)
        for urls in [IMAGES[:1], [IMAGES[1],"https://localhost/private"]]:
            with self.assertRaises(ValueError):
                b.handle(dict(action="compare_images",images=urls))
        vision.assert_not_called()
        vision.side_effect=ValueError("unavailable")
        with self.assertRaises(ValueError):
            b.handle(dict(action="compare_images",images=IMAGES))
        self.assertFalse(service.analysis_lock.locked())
        vision.side_effect=None
        vision.return_value={"verdict":"相似"}
        self.assertEqual(b.handle(dict(action="compare_images",images=IMAGES)),vision.return_value)

