"""Offline contract and routing tests for V5.2."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch
import io, json

import loop
import fieldwork as f
from project import Image

URL = "https://example.org/case"


class Tests(unittest.IsolatedAsyncioTestCase):
    def test_only_cited_target_counts_as_opened(self):
        out = [
            dict(
                type="web_search_call",
                status="completed",
                action={"type": "search", "url": URL},
            ),
            dict(
                type="message",
                content=[
                    dict(
                        text="some fact",
                        annotations=[dict(type="url_citation", url=URL)],
                    )
                ],
            ),
        ]
        self.assertIsNone(f.hosted_page(out, URL))
        out[0]["action"]["type"] = "open_page"
        self.assertEqual(f.hosted_page(out, URL)["summary"], "some fact")
        self.assertIsNone(f.hosted_page(out, URL + "x"))
        out[0]["action"]["type"] = "find_in_page"
        self.assertTrue(f.hosted_page(out, URL))
        out[1]["content"][0]["annotations"] = []
        self.assertIsNone(f.hosted_page(out, URL))

    def test_page(self):
        page = b'<body><a href="/index">Index</a><a href="/case#reel">Watch film</a><video src="/ok.mp4"></video><a href="file:///oops">No</a><script>hidden</script></body>'
        links, media = f.page_links(page, URL)
        self.assertEqual(len(links), 1)
        self.assertEqual(len(media), 2)
        self.assertNotIn("hidden", f.page_text(page))
        piece = f.excerpt("a" * 9800 + " xyz ", "xyz", 0)
        self.assertIn("xyz", piece["excerpt"])
        self.assertIsNone(f.excerpt("a" * 9800, "xyz", 0))
        self.assertEqual(f.excerpt("a" * 9800, "", 0)["next_offset"], 8000)

    def test_video_order_and_local_only(self):
        output = [
            dict(
                type="web_search_call",
                status="completed",
                action=dict(
                    type="search",
                    sources=[
                        dict(url=URL + ".pdf"),
                        dict(url="https://vimeo.com/film"),
                        dict(url=URL),
                    ],
                ),
            )
        ]
        self.assertEqual(
            [d["kind"] for d in f.sources(output, True)],
            ["播放器线索", "候选作品页", "相关文档"],
        )
        self.assertNotIn("import_media", [d["name"] for d in loop.TOOLS])

    async def test_no_unverified_fetch(self):
        for value in [
            "http://example.net/",
            "https://127.0.0.1/",
            "https://example.net:9910/",
            "https://" + "user:test" + "@example.org/",
            "file:///test",
            "https://localhost/",
        ]:
            self.assertFalse(f.clean_url(value))
        with patch.object(f, "hosted", AsyncMock()) as hosted:
            result, _ = await loop.tool(
                Path(),
                dict(name="read_page", arguments=json.dumps({"url": URL})),
                0,
                [],
            )
            self.assertIn("error", result)
            hosted.assert_not_called()
        with self.assertRaises(ValueError):
            await f.import_media(Path(), "https://example.com/test.mp4?token=1")

    async def test_image_search_to_next_model_call(self):
        data = io.BytesIO()
        Image.new("RGB", (90, 90), "blue").save(data, "PNG")
        img = dict(
            type="image_result",
            source_website_url=URL,
            image_url=URL + "/img.png",
            caption="test",
        )
        output = [
            dict(
                type="web_search_call",
                status="completed",
                results=[img, img],
                action={"type": "search"},
            )
        ]
        call = dict(
            type="function_call",
            name="search_images",
            arguments=json.dumps({"query": "binder clip"}),
            call_id="x",
        )
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            state = dict(
                turn=0, used=0, items=[dict(role="user", content="test")], urls=[]
            )
            with (
                patch.object(f, "hosted", AsyncMock(return_value=output)),
                patch.object(f, "thumbnail", AsyncMock(return_value=data.getvalue())),
                patch.object(
                    loop,
                    "request",
                    AsyncMock(
                        side_effect=[
                            [call],
                            [dict(type="message", content=[dict(text="done")])],
                        ]
                    ),
                ) as req,
            ):
                loop.write(root / "turn-01.json", dict(output=[call]))
                await loop.loop(root, state, 0)
                self.assertEqual(state["urls"], [URL])
                self.assertEqual(
                    req.await_args.args[2]["input"][-1]["content"][-1]["type"],
                    "input_image",
                )
                self.assertTrue((root / "研究资料.html").is_file())
                page = (root / "研究资料.html").read_text("utf8")
                self.assertIn("data:image/png;base64", page)
                self.assertIn(URL, page)
                self.assertEqual(state["used"], 0)

    async def test_browser_capture(self):
        async def stub(session, url, *args):
            return (
                b'<html><body style="font-size:45px">Example reference image<script>document.body.textContent="changed"</script></body></html>',
                url,
                "text/html",
            )

        with patch.object(f, "fetch", stub):
            d, p = await f.browse(URL, "0")
            self.assertEqual(d.get("text"), "Example reference image", str(d))
            self.assertEqual(len(p), 1)

    async def test_search_images_fallback(self):
        with (
            patch.object(f, "hosted", AsyncMock(side_effect=ValueError("unsupported"))),
            patch.object(
                f.research, "search_images", AsyncMock(return_value={"images": []})
            ),
        ):
            d, p = await f.images("test")
            self.assertFalse(p)
            self.assertIn("error", d)
            self.assertEqual(d["notes"], ["unsupported"])
