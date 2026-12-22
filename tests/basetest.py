import os
import time
import unittest
from scalekit import ScalekitClient
from scalekit.common.exceptions import ScalekitNotFoundException

from dotenv import load_dotenv
dotenv_path = os.path.join(os.path.dirname(__file__), '.env')
load_dotenv(dotenv_path)


class BaseTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        """ Before Class Method to initialize ScalekitClient """
        cls.scalekit_client = ScalekitClient(
            os.environ['SCALEKIT_ENV_URL'],
            os.environ['SCALEKIT_CLIENT_ID'],
            os.environ['SCALEKIT_CLIENT_SECRET'])

    def delete_later(self, func, *args, **kwargs):
        """ Register a delete call that runs after the test, even if the test fails.
        A missing object counts as already deleted. """
        def _cleanup():
            try:
                func(*args, **kwargs)
            except ScalekitNotFoundException:
                pass
        self.addCleanup(_cleanup)

    def tearDown(self):
        if os.environ.get('GITHUB_ACTIONS') == 'true':
            time.sleep(1)
