"""Start the menu ahead of the services that are still starting."""
import launcher

SCRIPT = launcher.Script(b'MENU', 'menu_priority.py', 'lg-moi3-menu-priority', ('RuntimeMaxSec=180s',))
