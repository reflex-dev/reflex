"""Constants of the reflex-components-ui-sdk package."""

# UI SDK is a beta whose api changes between releases, so an app installs the
# exact version the package is written against.
UI_SDK_VERSION = "0.1.0-beta.17"

# The packages a part of UI SDK needs in the browser.
CORE = "@ui-sdk/core"
REACT = "@ui-sdk/react"
DEPENDENCIES = (f"{CORE}@{UI_SDK_VERSION}", f"{REACT}@{UI_SDK_VERSION}")

# The directory of the web directory the modules of the primitives are written to.
WEB_DIR = "reflex-ui-sdk"

# The cascade layer UI SDK writes the little CSS of its behaviours into.
CSS_LAYER = "ui-sdk"
