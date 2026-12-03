# Optional native menu

Release tarballs of Bandicoot open the AI panels through `bcoot-ai` or the
Python console. If you build Bandicoot from source, `native-menu.patch` adds
a submenu at **Calculate -> AI Assistant** with entries for the chatbot, the
agent, and the wiring page.

    cd /path/to/bandicoot-source
    git apply /path/to/bandicoot-ai/patches/native-menu.patch

Then rebuild Bandicoot and run `install.sh` on the new installation as usual.

The patch was written against Bandicoot 0.3.1.3. It follows the pattern of
the neighbouring menu entries, but it has not been compiled or run yet.
