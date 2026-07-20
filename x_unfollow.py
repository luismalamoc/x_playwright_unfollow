#!/usr/bin/env python3
"""
X (Twitter) Playwright Unfollow Bot
-----------------------------------
Deja de seguir a TODAS las cuentas, excepto las que estén en trusted_accounts.json.
Se comporta igual que el bot de Instagram, pero adaptado a X.

Diferencia clave frente al bot de Instagram:
  * X detecta el login automatizado. Por eso NO escribimos usuario/contraseña.
    Usamos un CONTEXTO PERSISTENTE: inicias sesión a mano UNA vez en la ventana
    que abre el script, la sesión queda guardada en ./x_user_data y en las
    siguientes corridas ya entras directo.

Uso:
    python x_unfollow.py              # arranca, inicias sesión a mano y confirmas con YES
    python x_unfollow.py --max 40     # tope de unfollows por corrida
"""
import argparse
import asyncio
import json
import os
import random
import unicodedata

from playwright.async_api import async_playwright

# --------------------------------------------------------------------------- #
# Configuración
# --------------------------------------------------------------------------- #
HERE = os.path.dirname(os.path.abspath(__file__))
USER_DATA_DIR = os.path.join(HERE, "x_user_data")   # perfil persistente (sesión)
TRUSTED_FILE = os.path.join(HERE, "trusted_accounts.json")

BASE_URL = "https://x.com"


def strip_accents(text: str) -> str:
    """Quita acentos y pasa a minúsculas para comparar de forma robusta."""
    if not text:
        return ""
    nfkd = unicodedata.normalize("NFKD", text)
    no_accents = "".join(c for c in nfkd if not unicodedata.combining(c))
    return no_accents.lower()


def load_json(path, key, default):
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data.get(key, default)
    except FileNotFoundError:
        print(f"⚠️  No se encontró {os.path.basename(path)}, usando valores por defecto.")
        return default
    except Exception as e:
        print(f"❌ Error leyendo {os.path.basename(path)}: {e}")
        return default


class XUnfollowBot:
    def __init__(self, max_unfollows: int, headless: bool):
        self.max_unfollows = max_unfollows
        self.headless = headless

        raw_trusted = load_json(TRUSTED_FILE, "trusted_usernames", [])
        self.trusted = set(strip_accents(u).lstrip("@") for u in raw_trusted if u.strip())
        print(f"✅ {len(self.trusted)} cuentas de confianza (allowlist)")

        self.playwright = None
        self.context = None
        self.page = None
        self.my_handle = None

    # ---------------------------- utilidades ------------------------------- #
    async def human_delay(self, min_sec=1.0, max_sec=2.5):
        await asyncio.sleep(random.uniform(min_sec, max_sec))

    # ---------------------------- navegador -------------------------------- #
    async def start(self):
        print("🚀 Iniciando navegador con sesión persistente...")
        self.playwright = await async_playwright().start()
        # Contexto persistente = la sesión (cookies/login) se guarda en USER_DATA_DIR.
        self.context = await self.playwright.chromium.launch_persistent_context(
            USER_DATA_DIR,
            headless=self.headless,
            viewport={"width": 1280, "height": 900},
            user_agent=(
                "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
            ),
            args=["--disable-blink-features=AutomationControlled"],
        )
        self.page = self.context.pages[0] if self.context.pages else await self.context.new_page()
        self.page.set_default_timeout(30000)

    async def ensure_logged_in(self):
        """Verifica sesión; si no hay, espera a que el usuario entre a mano."""
        await self.page.goto(f"{BASE_URL}/home", wait_until="domcontentloaded")
        await self.human_delay(2, 4)

        if await self._get_my_handle():
            print(f"✅ Sesión activa como @{self.my_handle}")
            return True

        print("\n" + "=" * 60)
        print("🔐 No hay sesión iniciada.")
        print("   Inicia sesión MANUALMENTE en la ventana del navegador que se")
        print("   acaba de abrir (usuario, contraseña y 2FA si aplica).")
        print("   Cuando ya veas tu inicio (home), vuelve aquí y pulsa Enter.")
        print("=" * 60)
        if self.headless:
            print("❌ Estás en modo headless; no puedes iniciar sesión a mano.")
            print("   Ejecuta sin --headless la primera vez.")
            return False
        input("⏸️  Pulsa Enter cuando ya hayas iniciado sesión... ")

        await self.page.goto(f"{BASE_URL}/home", wait_until="domcontentloaded")
        await self.human_delay(2, 3)
        if await self._get_my_handle():
            print(f"✅ Sesión iniciada como @{self.my_handle}")
            return True

        print("❌ Sigo sin detectar la sesión. Aborto.")
        return False

    async def _get_my_handle(self) -> bool:
        """Obtiene tu @usuario desde el enlace de perfil de la barra lateral."""
        try:
            link = await self.page.query_selector('[data-testid="AppTabBar_Profile_Link"]')
            if not link:
                return False
            href = await link.get_attribute("href")  # "/miusuario"
            if href and href.startswith("/"):
                self.my_handle = href.strip("/").split("/")[0]
                return bool(self.my_handle)
        except Exception:
            return False
        return False

    # ---------------------------- lista following -------------------------- #
    async def go_to_following(self):
        url = f"{BASE_URL}/{self.my_handle}/following"
        print(f"📋 Abriendo lista de seguidos: {url}")
        await self.page.goto(url, wait_until="domcontentloaded")
        await self.human_delay(3, 5)
        await self.page.wait_for_selector('[data-testid="UserCell"]', timeout=20000)

    async def parse_cell(self, cell):
        """Extrae (handle, nombre, bio) de una UserCell."""
        try:
            text = await cell.inner_text()
        except Exception:
            return None
        lines = [l.strip() for l in text.split("\n") if l.strip()]
        handle = None
        for l in lines:
            if l.startswith("@") and " " not in l:
                handle = l.lstrip("@")
                break
        if not handle:
            return None
        name = lines[0] if lines else ""
        return {"handle": handle, "name": name}

    async def find_unfollow_button(self, cell):
        """Botón 'Siguiendo'/'Following' dentro de la celda."""
        btn = await cell.query_selector('button[data-testid$="-unfollow"]')
        if btn and await btn.is_visible():
            return btn
        # Respaldo por aria-label / texto
        for sel in (
            'button[aria-label^="Following"]',
            'button[aria-label^="Siguiendo"]',
            'button:has-text("Siguiendo")',
            'button:has-text("Following")',
        ):
            btn = await cell.query_selector(sel)
            if btn and await btn.is_visible():
                return btn
        return None

    async def confirm_unfollow(self) -> bool:
        try:
            confirm = await self.page.wait_for_selector(
                '[data-testid="confirmationSheetConfirm"]', timeout=4000
            )
            await confirm.click()
            return True
        except Exception:
            return False

    async def run(self):
        await self.go_to_following()

        processed = set()
        unfollowed = 0
        kept_trusted = 0
        no_new_streak = 0

        print(f"\n🎯 Dejando de seguir (excepto trusted) | tope: {self.max_unfollows}\n")

        while no_new_streak < 4 and unfollowed < self.max_unfollows:
            cells = await self.page.query_selector_all('[data-testid="UserCell"]')
            new_in_pass = False

            for cell in cells:
                if unfollowed >= self.max_unfollows:
                    break
                info = await self.parse_cell(cell)
                if not info or info["handle"] in processed:
                    continue
                processed.add(info["handle"])
                new_in_pass = True

                handle_norm = strip_accents(info["handle"])

                if handle_norm in self.trusted:
                    kept_trusted += 1
                    print(f"🛡️  Confianza  @{info['handle']}")
                    continue

                # No está en trusted -> dejar de seguir
                btn = await self.find_unfollow_button(cell)
                if not btn:
                    print(f"⚠️  Sin botón  @{info['handle']}")
                    continue
                try:
                    await btn.scroll_into_view_if_needed()
                    await self.human_delay(0.3, 0.8)
                    await btn.click()
                    if await self.confirm_unfollow():
                        unfollowed += 1
                        print(f"✅ Unfollow   @{info['handle']} — {info['name']}")
                        await self.human_delay(3, 6)  # pausa anti-baneo
                    else:
                        print(f"⚠️  No confirmó @{info['handle']}")
                except Exception as e:
                    print(f"❌ Error con  @{info['handle']}: {str(e)[:60]}")

                await self.human_delay(1, 2)

            if not new_in_pass:
                no_new_streak += 1
            else:
                no_new_streak = 0

            # Scroll para cargar más
            await self.page.mouse.wheel(0, 2200)
            await self.human_delay(2, 3.5)

        print("\n" + "=" * 60)
        print("🎉 PROCESO TERMINADO")
        print(f"   • Dejadas de seguir: {unfollowed}")
        print(f"   • Conservadas (trusted): {kept_trusted}")
        print(f"   • Total revisadas: {len(processed)}")
        print("=" * 60)

    async def close(self):
        try:
            if self.context:
                await self.context.close()
        except Exception:
            pass
        try:
            if self.playwright:
                await self.playwright.stop()
        except Exception:
            pass


async def main():
    parser = argparse.ArgumentParser(description="X (Twitter) unfollow: deja de seguir a todos menos los de trusted_accounts.json")
    parser.add_argument("--max", type=int, default=50,
                        help="Máximo de cuentas a dejar de seguir por corrida (anti-baneo). Default 50.")
    parser.add_argument("--headless", action="store_true",
                        help="Sin ventana. Solo si ya iniciaste sesión antes.")
    args = parser.parse_args()

    print("🔥 X (Twitter) Playwright Unfollow Bot")
    print("=" * 45)

    bot = XUnfollowBot(max_unfollows=args.max, headless=args.headless)
    try:
        await bot.start()
        if not await bot.ensure_logged_in():
            return

        print("\n" + "=" * 45)
        print("⚠️  Esto dejará de seguir a TODAS las cuentas que sigues,")
        print("   excepto las que estén en trusted_accounts.json.")
        proceed = input("🚨 ¿Quieres continuar? (escribe 'YES'): ").strip()

        if proceed == "YES":
            await bot.run()
        else:
            print("✅ Proceso cancelado por el usuario")

        if not args.headless:
            input("\n🏁 Pulsa Enter para cerrar el navegador...")
    except KeyboardInterrupt:
        print("\n⏹️  Interrumpido por el usuario")
    except Exception as e:
        print(f"❌ Error inesperado: {e}")
        import traceback
        traceback.print_exc()
    finally:
        await bot.close()


if __name__ == "__main__":
    asyncio.run(main())
