"""Public ONCA identity and stable compatibility identifiers.

The product is branded as ONCA.  Existing ``Axiom`` profile folders and the
``axiom://`` internal scheme deliberately remain stable so upgrading does not
strand bookmarks, sessions, cookies, sync state, or installed plugins.
"""

BRAND_NAME = "ONCA"
PRODUCT_NAME = "ONCA Browser"
PUBLISHER_NAME = "ONCA Project"
APP_ID = "Onca.Browser.1"
EXECUTABLE_NAME = "ONCA.exe"
PLUGIN_HOST_EXECUTABLE = "OncaPluginHost.exe"

# Compatibility contracts.  Do not rename without an explicit data migration.
LEGACY_DATA_DIR = "Axiom"
INTERNAL_SCHEME = "axiom"

