from django.http import HttpResponse, HttpResponseRedirect
from django.test import RequestFactory, SimpleTestCase

from game.middleware import NavigationMiddleware


class NavigationMiddlewareTests(SimpleTestCase):
    def setUp(self):
        self.factory = RequestFactory()

    def redirect(self, request):
        response = HttpResponseRedirect("/echos/?page=1#echo-7")
        response.set_cookie("navigation-test", "retained")
        return response

    def test_enhanced_redirect_preserves_fragment_and_cookies(self):
        request = self.factory.post("/echos/7/reaction/", HTTP_X_LUMEN_NAVIGATION="true")
        response = NavigationMiddleware(self.redirect)(request)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["X-Lumen-Redirect"], "/echos/?page=1#echo-7")
        self.assertNotIn("Location", response)
        self.assertEqual(response.cookies["navigation-test"].value, "retained")
        self.assertEqual(response["Cache-Control"], "no-store")
        self.assertIn("X-Lumen-Navigation", response["Vary"])

    def test_native_redirect_keeps_status_and_location(self):
        response = NavigationMiddleware(self.redirect)(self.factory.get("/echos/"))
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response["Location"], "/echos/?page=1#echo-7")
        self.assertNotIn("X-Lumen-Redirect", response)
        self.assertIn("X-Lumen-Navigation", response["Vary"])

    def test_normal_page_and_method_preserving_redirect_are_unchanged(self):
        for status in (200, 307, 308):
            with self.subTest(status=status):
                response = HttpResponse("unchanged", status=status)
                response["Location"] = "/echos/"
                result = NavigationMiddleware(lambda request: response)(
                    self.factory.get("/echos/", HTTP_X_LUMEN_NAVIGATION="true")
                )
                self.assertIs(result, response)
                self.assertEqual(result.status_code, status)
                self.assertEqual(result.content, b"unchanged")
                self.assertNotIn("X-Lumen-Redirect", result)
