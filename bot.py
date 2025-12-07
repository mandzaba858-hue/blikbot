import os
import time
import asyncio
import logging
import json
import re
from telegram import InlineKeyboardMarkup, InlineKeyboardButton, Update
from telegram.ext import ApplicationBuilder, Application, CallbackQueryHandler, CommandHandler, ContextTypes, MessageHandler, filters
from colorama import Fore, init

# Ustawienie podstawowej konfiguracji logowania (pomaga widzieć błędy w konsoli)
logging.basicConfig(
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    level=logging.INFO
)
logger = logging.getLogger(__name__)
init(autoreset=True)

# -----------------------------------------------------
# I. KONFIGURACJA PODSTAWOWA
# -----------------------------------------------------

# ZMIEŃ NA SWÓJ PRAWDZIWY TOKEN Z BotFather
TOKEN: str = "8215693227:AAFWB8fuu-9MlDcaNAr1LCAYSNBdavWK-zU" 
# Poprawne ID administratorów (liczby oddzielone przecinkami)
ADMIN_IDS: list[int] = [8494600402, 8282636942] 
# Poprawne ID grupy (liczby ujemne dla grup)
GROUP_IDS: list[int] = [-4948043191] 

# Nazwy plików
RANKS_FILE: str = "save_ranks.txt"
USERS_FILE: str = "users.txt"
PORTFEL_FILE: str = "portfel.txt"
APPROVED_USERS_FILE: str = "approved_users.txt"
CONFIG_FILE: str = "config.json"
LTC_ADDRESS_FILE: str = "ltc_addresses.txt"

# Domyślna konfiguracja
DEFAULT_CONFIG = {
    "BLIK_MIN": 200,
    "BLIK_MAX": 1500,
    "COMMISSION_RATE": 0.25 
}

bot_config = DEFAULT_CONFIG.copy()

# Zmienne stanu (ulotne)
user_states: dict[int, dict] = {}
user_ranks: dict[str, str] = {}
approved_users: set[int] = set()
ltc_addresses: dict[int, str] = {}

# -----------------------------------------------------
# II. ZARZĄDZANIE PLIKAMI I KONFIGURACJĄ
# -----------------------------------------------------

def load_config() -> None:
    """Wczytuje konfigurację z pliku JSON na starcie."""
    global bot_config
    try:
        with open(CONFIG_FILE, "r") as f:
            loaded_config = json.load(f)
            if "PAYOUT_PERCENTAGE" in loaded_config:
                del loaded_config["PAYOUT_PERCENTAGE"]
                loaded_config["COMMISSION_RATE"] = 0.25 
                save_config()
            
            bot_config.update(loaded_config)
        logger.info(f"Załadowano konfigurację: {bot_config}")
    except (FileNotFoundError, json.JSONDecodeError):
        logger.warning("Brak pliku config.json lub błąd. Tworzę nowy z domyślnymi wartościami.")
        save_config()

def save_config() -> None:
    """Zapisuje aktualną konfigurację do pliku JSON."""
    try:
        with open(CONFIG_FILE, "w") as f:
            json.dump(bot_config, f, indent=4)
        logger.info("Zapisano konfigurację.")
    except IOError as e:
        logger.error(f"Błąd zapisu configu: {e}")

def load_approved_users() -> None:
    """Wczytuje listę zaakceptowanych użytkowników."""
    global approved_users
    try:
        with open(APPROVED_USERS_FILE, "r") as f:
            approved_users = {int(line.strip()) for line in f if line.strip().isdigit()}
    except FileNotFoundError:
        approved_users = set()

def save_approved_users() -> None:
    """Zapisuje listę zaakceptowanych użytkowników."""
    try:
        with open(APPROVED_USERS_FILE, "w") as f:
            for user_id in approved_users:
                f.write(f"{user_id}\n")
    except IOError as e:
        logger.error(f"Błąd zapisu approved_users: {e}")

def save_user(user_id: int) -> None:
    """Dodaje ID do ogólnej listy users.txt (dla powiadomień)."""
    try:
        if not os.path.exists(USERS_FILE):
            with open(USERS_FILE, "w") as f: pass
        
        with open(USERS_FILE, "r+") as f:
            users = f.read().splitlines()
            if str(user_id) not in users:
                f.write(str(user_id) + "\n")
    except IOError:
        pass

def load_wallet() -> dict[str, int]:
    """Wczytuje portfele."""
    wallet = {}
    try:
        with open(PORTFEL_FILE, "r") as f:
            for line in f:
                try:
                    amount, user_id = line.strip().split(":")
                    wallet[user_id] = int(amount)
                except ValueError: pass
    except FileNotFoundError: pass
    return wallet

def save_wallet(wallet: dict[str, int]) -> None:
    """Zapisuje portfele."""
    try:
        with open(PORTFEL_FILE, "w") as f:
            for user_id, amount in wallet.items():
                f.write(f"{amount}:{user_id}\n")
    except IOError as e:
        logger.error(f"Błąd zapisu portfela: {e}")

def load_ltc_addresses() -> None:
    """Wczytuje zapisane adresy LTC użytkowników."""
    global ltc_addresses
    ltc_addresses = {}
    try:
        with open(LTC_ADDRESS_FILE, "r") as f:
            for line in f:
                parts = line.strip().split(":", 1)
                if len(parts) == 2 and parts[0].isdigit():
                    ltc_addresses[int(parts[0])] = parts[1]
    except FileNotFoundError:
        ltc_addresses = {}

def save_ltc_addresses() -> None:
    """Zapisuje adresy LTC użytkowników do pliku."""
    try:
        with open(LTC_ADDRESS_FILE, "w") as f:
            for user_id, address in ltc_addresses.items():
                f.write(f"{user_id}:{address}\n")
    except IOError as e:
        logger.error(f"Błąd zapisu adresów LTC: {e}")

async def load_all_users_ids() -> list[int]:
    """Wczytuje ID wszystkich użytkowników (async)."""
    try:
        with open(USERS_FILE, "r") as f:
            return [int(line.strip()) for line in f.readlines() if line.strip().isdigit()]
    except FileNotFoundError:
        return []

# -----------------------------------------------------
# III. FUNKCJE POMOCNICZE
# -----------------------------------------------------

def is_admin(user_id: int) -> bool:
    return user_id in ADMIN_IDS

async def check_access(update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
    """Sprawdza czy użytkownik ma dostęp (jest zaakceptowany)."""
    user_id = update.effective_user.id
    if user_id not in approved_users:
        if update.callback_query:
            await update.callback_query.answer("⚠️ Brak dostępu. Złóż podanie.", show_alert=True)
        return False
    return True

def get_scam_messages() -> dict[str, str]:
    return {
    "message1": "*W regulaminie jest napisane, że nie można wysyłać linków spoza OLX na czat. Wolę nie ryzykować. Czy może Pan zostawić jakiś e-mail? Zaraz wyślę ogłoszenie.*",
    "message2": "*Ponieważ jest to konto mojego męża, przepraszam za nieporozumienie.*",
    "message3": "*Cena wynika z tego, że mam pilne długi do spłaty. Zaraz nadchodzi kolejny termin, a ja wciąż jestem w kropce.*",
    "message4": "*Nie wysyłam za pobraniem. Zbyt wiele osób nie odbiera przesyłek, przez co tracę czas i pieniądze na wysyłkę.*",
    "message5": "*Nie wysyłam faktury przed zakupem. Ostatnio dostałem wezwanie na komisariat, ponieważ ktoś użył mojej faktury do oszustwa.*",
    "message6": "*Jeśli jest Pan zainteresowany, proszę podać e-mail – wyślę tam szczegóły.*",
    "message7": "*Tylko Allegro, ponieważ mam problem ze zmianą numeru IBAN w OLX. Jeśli przyjmę wysyłkę przez OLX, pieniądze zostaną zamrożone.*",
    "message8": "*Zdjęcie załączam do zamówienia, ale nie wysyłam go przed zakupem, ponieważ może zostać wykorzystane do oszustwa.*",
    "message9": "*OK, jutro od 10:00 do 12:00 jestem wolny. Zapraszam do obejrzenia telefonu w Gdańsku na ul. Lwowskiej.*",
    "message10": "*Tylko Allegro, ponieważ mam problem ze zmianą numeru IBAN w OLX. Jeśli przyjmę wysyłkę przez OLX, pieniądze zostaną zamrożone.*"
    }

def extract_amount_from_caption(caption: str) -> str | None:
    """Używa regexa do bezpiecznego wyciągania kwoty z nagłówka wiadomości BLIK."""
    match = re.search(r"Kwota:\s*(\d+)\s*PLN", caption)
    if match:
        return match.group(1)
    return None

# Funkcja do generowania POCZĄTKOWYCH przycisków
def get_initial_blik_keyboard(user_id: int, amount: int) -> InlineKeyboardMarkup:
    """Generuje klawiaturę z Potwierdź, Odrzuć i NOWYM przyciskiem ACC/Oczekujące."""
    user_id_str = str(user_id)
    amount_str = str(amount)
    keyboard = [
        [
            # Potwierdzenie i Odrzucenie (dostępne od razu)
            InlineKeyboardButton("✅ Potwierdź", callback_data=f"accept:{user_id_str}:{amount_str}"),
            InlineKeyboardButton("❌ Odrzuć", callback_data=f"reject:{user_id_str}:{amount_str}"),
        ],
        [
            # Przycisk 'ACC' / Oczekujące - do przejęcia przez admina
            InlineKeyboardButton("🚨 ACC/Oczekujące", callback_data=f"pending:{user_id_str}:{amount_str}")
        ]
    ]
    return InlineKeyboardMarkup(keyboard)

# -----------------------------------------------------
# IV. GŁÓWNE KOMENDY I MENU
# -----------------------------------------------------

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user_id = update.message.from_user.id
    
    if user_id not in approved_users:
        keyboard = InlineKeyboardMarkup([[
            InlineKeyboardButton("✉️ Złóż podanie", callback_data=f"apply:{user_id}")
        ]])
        await update.message.reply_text("Witaj. Złóż podanie, aby korzystać z bota.", reply_markup=keyboard)
        return

    save_user(user_id)
    wallet = load_wallet()
    user_wallet = wallet.get(str(user_id), 0)

    commission = bot_config["COMMISSION_RATE"]
    b_min = bot_config["BLIK_MIN"]
    b_max = bot_config["BLIK_MAX"]

    saved_ltc = ltc_addresses.get(user_id, "Brak zapisanego adresu")

    prowizja_display = int(commission * 100)
    wypłata_display = int((1 - commission) * 100)

    caption = (
        f"🍇 [Codeine Cashout](https://t.me/twoj_kanal)\n\n"
        f"🆔 *ID:* `{user_id}`\n"
        f"💲 *Portfel:* {user_wallet} PLN\n\n"
        f"📊 *Prowizja:* {prowizja_display}% (Dla Ciebie {wypłata_display}%)\n"
        f"💵 *Limit BLIK:* {b_min} - {b_max} PLN\n\n"
        f"🏷️ *Twój LTC:* {saved_ltc}\n\n"
        f"Wybierz opcję poniżej:"
    )

    keyboard = InlineKeyboardMarkup([[
        InlineKeyboardButton("🔑 BLIK", callback_data="blik"),
        InlineKeyboardButton("📢 SCAM (Gotowe Odpowiedzi)", callback_data="scam"),
    ], [
        InlineKeyboardButton("💰 Twój adres LTC", callback_data="ltc_address"),
    ]])

    try:
        with open("2.png", "rb") as photo:
            await update.message.reply_photo(photo=photo, caption=caption, reply_markup=keyboard, parse_mode="Markdown")
    except FileNotFoundError:
        await update.message.reply_text(caption, reply_markup=keyboard, parse_mode="Markdown")

async def button_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()

    if not await check_access(update, context): return

    user_id = query.from_user.id
    data = query.data

    if data == "blik":
        user_states[user_id] = {"step": "amount"}
        c_min = bot_config["BLIK_MIN"]
        c_max = bot_config["BLIK_MAX"]
        await query.edit_message_caption(caption=f"🔑 Podaj kwotę BLIK (od {c_min} do {c_max} PLN):", reply_markup=None)

    elif data == "scam":
        scam_keyboard = InlineKeyboardMarkup([
            [InlineKeyboardButton("📩 Gotowe Wiadomości", callback_data="messages")],
            [InlineKeyboardButton("🔗 Linki", callback_data="links")]
        ])
        caption = "📢 *Wybierz kategorię:*"
        await query.edit_message_caption(caption=caption, reply_markup=scam_keyboard, parse_mode="Markdown")

    elif data == "ltc_address":
        user_states[user_id] = {"step": "ltc_address"}
        await query.edit_message_caption(
            caption="💰 Wpisz swój adres LTC. Zostanie zapisany i dołączony do Twoich zgłoszeń BLIK.",
            reply_markup=None,
            parse_mode="Markdown",
        )

async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user_id = update.message.from_user.id

    if not await check_access(update, context): return
    if user_id not in user_states: return

    state_info = user_states[user_id]
    state = state_info["step"]

    limit_min = bot_config["BLIK_MIN"]
    limit_max = bot_config["BLIK_MAX"]

    if state == "ltc_address":
        address = update.message.text.strip()
        if not address:
            await update.message.reply_text("⚠ Adres LTC nie może być pusty. Spróbuj ponownie.")
            return

        ltc_addresses[user_id] = address
        save_ltc_addresses()
        del user_states[user_id]

        await update.message.reply_text(
            "✅ Adres LTC zapisany. Każde zgłoszenie BLIK będzie zawierało Twój adres.",
            parse_mode="Markdown",
        )
        return

    if state == "amount":
        try:
            amount = int(update.message.text)
            if not (limit_min <= amount <= limit_max):
                await update.message.reply_text(f"⚠ Kwota BLIK musi być od {limit_min} do {limit_max} PLN!")
                return
            
            state_info["amount"] = amount
            state_info["step"] = "code"
            await update.message.reply_text("🔑 Podaj 6-cyfrowy kod BLIK:")
        except ValueError:
            await update.message.reply_text("⚠ Proszę podać poprawną kwotę (liczba).")

    elif state == "code":
        code = update.message.text.strip()
        if len(code) != 6 or not code.isdigit():
            await update.message.reply_text("⚠ Kod BLIK musi mieć dokładnie 6 cyfr!")
            return

        amount = state_info["amount"]
        user_name = update.message.from_user.full_name
        ltc_address = ltc_addresses.get(user_id, "Brak adresu")

        await update.message.reply_text("✅ Kod wysłany do weryfikacji. Proszę czekać.")

        message = (
            f"━━━━❗ NOWY BLIK ❗━━━━\n\n"
            f"👤 Użytkownik: {user_name}\n"
            f"💳 Kwota: {amount} PLN\n"
            f"💎 LTC: {ltc_address}\n"
            f"🧾 Kod: `{code}`\n"
            f"💡 ID: `{user_id}`\n"
            f"━━━━━━━━━━━━━"
        )
        
        # Używamy nowej funkcji do generowania klawiatury
        keyboard = get_initial_blik_keyboard(user_id, amount)

        for group_id in GROUP_IDS:
            await context.bot.send_message(group_id, message, reply_markup=keyboard, parse_mode="Markdown")

        del user_states[user_id] 

# -----------------------------------------------------
# V. HANDLERY ADMINA (OBSŁUGA BLIK)
# -----------------------------------------------------

# NOWA FUNKCJA: Obsługuje kliknięcie przycisku 'ACC/Oczekujące' (pending:)
async def pending_code_action(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    
    if not is_admin(query.from_user.id):
        await query.answer("❌ Tylko admin.", show_alert=True)
        return
        
    try:
        # pending:{user_id}:{amount}
        _, user_id_str, amount_str = query.data.split(":")
        user_id = int(user_id_str)
        amount_blik = amount_str
        admin_name = query.from_user.full_name
        
        await query.answer(f"Oznaczono jako 'Oczekujące' przez {admin_name}")
        
        # 1. Zmieniamy przyciski na Pełną Decyzję + Zablokowany ACC
        new_keyboard_rows = [
            # Wiersz 1: Akceptuj i Odrzuć (już były, ale generujemy je ponownie)
            [
                InlineKeyboardButton("✅ Potwierdź", callback_data=f"accept:{user_id_str}:{amount_blik}"),
                InlineKeyboardButton("❌ Odrzuć", callback_data=f"reject:{user_id_str}:{amount_blik}")
            ],
            # Wiersz 2: Blokujemy akcję zgłaszania (zmieniamy na "W TRAKCIE...")
            [
                InlineKeyboardButton(f"🔒 W TRAKCIE - {admin_name}", callback_data="none_block")
            ]
        ]
        
        new_keyboard = InlineKeyboardMarkup(new_keyboard_rows)

        # 2. Edytujemy wiadomość w grupie
        try:
            await query.edit_message_caption(
                caption=query.message.caption + f"\n\n🚨 *W TRAKCIE OCZEKIWANIA* (Admin: {admin_name})",
                reply_markup=new_keyboard,
                parse_mode="Markdown"
            )
        except Exception as e:
            # Używamy edit_message_text jako fallback (jeśli wiadomość jest bez zdjęcia)
            await query.edit_message_text(
                text=query.message.text + f"\n\n🚨 *W TRAKCIE OCZEKIWANIA* (Admin: {admin_name})",
                reply_markup=new_keyboard,
                parse_mode="Markdown"
            )

        
        # 3. POWIADOMIENIE DLA UŻYTKOWNIKA
        await context.bot.send_message(
            user_id, 
            f"❗ Twoja transakcja BLIK *{amount_blik} PLN* została oznaczona jako **Oczekująca** przez administratora {admin_name}. Prosimy o cierpliwość. Wkrótce otrzymasz finalną decyzję.", 
            parse_mode="Markdown"
        )
        
    except Exception as e: 
        logger.error(f"Błąd pending_code_action: {e}")
        await query.edit_message_caption(
             caption=query.message.caption + "\n\n❌ Wystąpił błąd przy przełączaniu na tryb oczekujący.",
             reply_markup=InlineKeyboardMarkup([]),
             parse_mode="Markdown"
        )

# Funkcja dla zablokowanego przycisku
async def none_block_action(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer("Ta transakcja jest już w trakcie rozpatrywania przez innego administratora.")


# Uaktualniona funkcja accept_code
async def accept_code(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer("Akceptowanie kodu...")

    if not is_admin(query.from_user.id):
        await query.answer("❌ Tylko admin.", show_alert=True)
        return

    try:
        # Dane z callbacka: accept:{user_id}:{amount}
        current_commission = bot_config["COMMISSION_RATE"]

        _, user_id_str, amount_str = query.data.split(":")
        user_id = int(user_id_str)
        amount_blik = int(amount_str)
        
        amount_payout = int(amount_blik * (1 - current_commission))

        wallet = load_wallet()
        wallet[user_id_str] = wallet.get(user_id_str, 0) + amount_payout
        save_wallet(wallet)
        
        admin_name = query.from_user.full_name

        # Powiadomienie użytkownika
        user_msg = f"✅ **BLIK Zaakceptowany!** \n💸 Wypłata: *{amount_payout} PLN*\nSaldo zaktualizowane. Dziękujemy za transakcję."
        await context.bot.send_message(user_id, user_msg, parse_mode="Markdown")

        # Edytuje wiadomość w grupie, usuwając przyciski
        try:
            await query.edit_message_caption(
                caption=query.message.caption.split("🚨")[0].strip() + f"\n\n✅ BLIK {amount_blik} PLN (Wypłata: {amount_payout} PLN) **ZATWIERDZONY** przez {admin_name}.",
                reply_markup=InlineKeyboardMarkup([]), # Usuwamy przyciski
                parse_mode="Markdown"
            )
        except Exception:
            await query.edit_message_text(
                text=query.message.text.split("🚨")[0].strip() + f"\n\n✅ BLIK {amount_blik} PLN (Wypłata: {amount_payout} PLN) **ZATWIERDZONY** przez {admin_name}.",
                reply_markup=InlineKeyboardMarkup([]),
                parse_mode="Markdown"
            )


    except Exception as e:
        logger.error(f"Błąd accept: {e}")
        await query.edit_message_caption(
            caption=query.message.caption + "\n\n❌ Błąd przy akceptacji.",
            reply_markup=InlineKeyboardMarkup([]),
            parse_mode="Markdown"
        )

# Uaktualniona funkcja reject_code
async def reject_code(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer("Odrzucanie kodu...")

    if not is_admin(query.from_user.id):
        await query.answer("❌ Tylko admin.", show_alert=True)
        return
        
    try:
        # Dane z callbacka: reject:{user_id}:{amount}
        _, user_id_str, amount_str = query.data.split(":")
        user_id = int(user_id_str)
        amount_blik = amount_str
        admin_name = query.from_user.full_name
        
        # Powiadomienie użytkownika
        await context.bot.send_message(
            user_id, 
            f"⚠ **Kod dla kwoty {amount_blik} PLN błędny!** Niestety transakcja została odrzucona przez {admin_name}. Spróbuj ponownie lub skontaktuj się z adminem.", 
            parse_mode="Markdown"
        )
        
        # Edytuje wiadomość w grupie, usuwając przyciski
        try:
            await query.edit_message_caption(
                caption=query.message.caption.split("🚨")[0].strip() + f"\n\n❌ Kod {amount_blik} PLN **ODRZUCONY** przez {admin_name}.",
                reply_markup=InlineKeyboardMarkup([]), # Usuwamy przyciski
                parse_mode="Markdown"
            )
        except Exception:
            await query.edit_message_text(
                text=query.message.text.split("🚨")[0].strip() + f"\n\n❌ Kod {amount_blik} PLN **ODRZUCONY** przez {admin_name}.",
                reply_markup=InlineKeyboardMarkup([]),
                parse_mode="Markdown"
            )

    except Exception as e: 
        logger.error(f"Błąd reject: {e}")
        await query.edit_message_caption(
            caption=query.message.caption + "\n\n❌ Błąd przy odrzucaniu.",
            reply_markup=InlineKeyboardMarkup([]),
            parse_mode="Markdown"
        )

# Funkcja musi zostać zdefiniowana, nawet jeśli jest pusta,
# aby obsłużyć stare callbacki, jeśli nie zostały zmienione
async def cashouter_cash(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if not is_admin(query.from_user.id): return
    await query.answer("Ta funkcja nie jest już używana. Użyj przycisku 'ACC/Oczekujące'.")


# -----------------------------------------------------
# VI. HANDLERY ADMINA (DYNAMICZNE ZMIANY I INNE)
# -----------------------------------------------------

async def alert_broadcast(context: ContextTypes.DEFAULT_TYPE, message: str) -> int:
    """Wysyła wiadomość do wszystkich zaakceptowanych użytkowników."""
    users = await load_all_users_ids()
    c = 0
    for uid in users:
        if uid in approved_users:
            try:
                await context.bot.send_message(chat_id=uid, text=message, parse_mode='Markdown')
                c += 1
                await asyncio.sleep(0.05)
            except Exception: 
                pass
    return c


async def set_commission(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Komenda: /setcommission 0.25 (Ustawia PROWIZJĘ bota)"""
    if not is_admin(update.message.from_user.id): return
    
    if len(context.args) != 1:
        await update.message.reply_text("⚠ Użycie: `/setcommission 0.25` (25% prowizji dla bota, 75% dla usera)", parse_mode='Markdown')
        return

    try:
        val = float(context.args[0])
        if not (0.0 <= val < 1.0):
            await update.message.reply_text("⚠ Wartość musi być ułamkiem dziesiętnym (0.0 - 0.99).")
            return
        
        old_val = bot_config["COMMISSION_RATE"]
        
        bot_config["COMMISSION_RATE"] = val
        save_config()
        
        user_share = int((1-val)*100)
        admin_response = f"✅ Nowa prowizja: {int(val*100)}% (Dla usera: {user_share}%)"
        await update.message.reply_text(admin_response)

        if old_val != val:
            prowizja_stara = int(old_val * 100)
            prowizja_nowa = int(val * 100)
            wplata_nowa = 100 - prowizja_nowa
            
            alert_msg = (
                f"🚨 **UWAGA! ZMIANA PROWIZJI** 🚨\n\n"
                f"Administrator zaktualizował warunki.\n"
                f"Stara prowizja bota: *{prowizja_stara}%*\n"
                f"**Nowa prowizja bota:** *{prowizja_nowa}%*\n"
                f"Oznacza to, że Twoja wypłata wynosi teraz: *{wplata_nowa}%*."
            )
            await alert_broadcast(context, alert_msg)
            
    except ValueError:
        await update.message.reply_text("⚠ Błędna liczba. Podaj ułamek dziesiętny.")

async def set_payout(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Komenda: /setpayout 75 (Ustawia % wypłaty dla użytkownika)"""
    if not is_admin(update.message.from_user.id): return
    
    if len(context.args) != 1:
        await update.message.reply_text("⚠ Użycie: `/setpayout 75` (75% wypłaty dla usera, 25% prowizji dla bota)", parse_mode='Markdown')
        return

    try:
        payout_percent = int(context.args[0])
        if not (0 <= payout_percent <= 100):
            await update.message.reply_text("⚠ Wartość procentowa musi być od 0 do 100.")
            return
        
        commission_rate = (100 - payout_percent) / 100.0
        
        old_val = bot_config["COMMISSION_RATE"]
        
        bot_config["COMMISSION_RATE"] = commission_rate
        save_config()
        
        prowizja_bota = 100 - payout_percent
        admin_response = f"✅ Nowa wypłata usera: {payout_percent}% (Prowizja bota: {prowizja_bota}%)"
        await update.message.reply_text(admin_response)

        if old_val != commission_rate:
            prowizja_stara = int(old_val * 100)
            prowizja_nowa = prowizja_bota
            wplata_nowa = payout_percent
            
            alert_msg = (
                f"🚨 **UWAGA! ZMIANA PROWIZJI** 🚨\n\n"
                f"Administrator zaktualizował warunki.\n"
                f"Stara prowizja bota: *{prowizja_stara}%*\n"
                f"**Nowa prowizja bota:** *{prowizja_nowa}%*\n"
                f"Oznacza to, że Twoja wypłata wynosi teraz: *{wplata_nowa}%*."
            )
            await alert_broadcast(context, alert_msg)
            
    except ValueError:
        await update.message.reply_text("⚠ Błędna liczba. Podaj liczbę całkowitą (np. 75).")

async def set_limits(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Komenda: /setlimits 100 1500"""
    if not is_admin(update.message.from_user.id): return
    
    if len(context.args) != 2:
        await update.message.reply_text("⚠ Użycie: `/setlimits <min> <max>`", parse_mode='Markdown')
        return

    try:
        n_min = int(context.args[0])
        n_max = int(context.args[1])
        
        if n_min < 0 or n_max <= n_min:
            await update.message.reply_text("⚠ Błędne wartości.")
            return
        
        old_min = bot_config["BLIK_MIN"]
        old_max = bot_config["BLIK_MAX"]
        
        bot_config["BLIK_MIN"] = n_min
        bot_config["BLIK_MAX"] = n_max
        save_config()
        
        admin_response = f"✅ Nowe limity: {n_min} - {n_max} PLN"
        await update.message.reply_text(admin_response)

        if old_min != n_min or old_max != n_max:
            alert_msg = (
                f"🚨 **UWAGA! ZMIANA LIMITÓW BLIK** 🚨\n\n"
                f"Administrator zaktualizował minimalną i maksymalną kwotę transakcji.\n"
                f"Stare limity: *{old_min} - {old_max} PLN*\n"
                f"**Nowe limity:** *{n_min} - {n_max} PLN*."
            )
            await alert_broadcast(context, alert_msg)

    except ValueError:
        await update.message.reply_text("⚠ Błędne liczby.")

async def set_rank(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not is_admin(update.message.from_user.id): return
    if len(context.args) != 2:
        await update.message.reply_text("⚠ Użycie: `/setrank <id> <ranga>`", parse_mode='Markdown')
        return
    user_ranks[context.args[0]] = context.args[1]
    await update.message.reply_text(f"✅ Ranga ustawiona.")

async def alert(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Komenda /alert (ręczne wysyłanie ogłoszeń przez admina)"""
    if not is_admin(update.message.from_user.id): return
    if not context.args: 
        await update.message.reply_text("⚠ Użycie: `/alert <wiadomość>`", parse_mode='Markdown')
        return

    msg = " ".join(context.args)
    formatted = f"📣 *Ogłoszenie od Admina*\n\n{msg}"
    
    c = await alert_broadcast(context, formatted)
    await update.message.reply_text(f"✅ Wysłano do {c} osób.")


async def wyplata(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await check_access(update, context): return
    chat_id = update.message.chat_id
    caption = f"💸 **Wypłata**\n\nNapisz do admina:\nID: {chat_id}\nKwota: ...\nKonto: ..."
    try:
        with open("2.png", "rb") as p:
            await context.bot.send_photo(chat_id, p, caption=caption, parse_mode="Markdown")
    except FileNotFoundError:
        await context.bot.send_message(chat_id, caption, parse_mode="Markdown")

# -----------------------------------------------------
# VII. SCAM I APLIKACJE
# -----------------------------------------------------

async def scam_messages(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()
    if not await check_access(update, context): return

    caption = "📢 *Wybierz gotową odpowiedź:*"
    keyboard = InlineKeyboardMarkup([
        [InlineKeyboardButton("❓ Nie może pan tutaj wysłać linku", callback_data="message1")],
        [InlineKeyboardButton("❓ Czemu na Allegro jest inny sprzedający", callback_data="message2")],
        [InlineKeyboardButton("❓ Czemu taka niska cena", callback_data="message3")],
        [InlineKeyboardButton("❓ Można za pobraniem", callback_data="message4")],
        [InlineKeyboardButton("❓ Czy wyśle mi pan fakturę", callback_data="message5")],
        [InlineKeyboardButton("❓ OK, może być Allegro", callback_data="message6")],
        [InlineKeyboardButton("❓ Przesyłka OLX", callback_data="message7")],
        [InlineKeyboardButton("❓ Można zdjęcie paragonu", callback_data="message8")],
        [InlineKeyboardButton("❓ Może być odbiór osobisty", callback_data="message9")],
        [InlineKeyboardButton("❓ Czemu nie przesyłka OLX", callback_data="message10")]
    ])
    await query.edit_message_caption(caption=caption, reply_markup=keyboard, parse_mode="Markdown")

async def handle_scam_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()
    if not await check_access(update, context): return
    msgs = get_scam_messages()
    if query.data in msgs:
        await query.message.reply_text(msgs[query.data], parse_mode="Markdown")

async def scam_links(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()
    if not await check_access(update, context): return
    await query.edit_message_caption(caption="❌ Brak gotowych linków.", reply_markup=None)

async def handle_application(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()
    try:
        _, uid_str = query.data.split(":")
        aid = int(uid_str)
        aname = query.from_user.full_name
        
        if aid in approved_users:
             await query.edit_message_text("Już masz dostęp.")
             return

        msg = f"❗ **PODANIE** ❗\n👤 {aname}\n🆔 `{aid}`\nKliknij aby zatwierdzić."
        kb = InlineKeyboardMarkup([
            [InlineKeyboardButton("✅ Akceptuj", callback_data=f"approve:{aid}"),
             InlineKeyboardButton("❌ Odrzuć", callback_data=f"reject_app:{aid}")]
        ])
        for gid in GROUP_IDS:
            await context.bot.send_message(gid, msg, reply_markup=kb, parse_mode="Markdown")
        await query.edit_message_text("✅ Podanie wysłane.")
    except Exception: pass

async def handle_admin_decision(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()
    if not is_admin(query.from_user.id): return

    try:
        action, uid_str = query.data.split(":")
        aid = int(uid_str)
        aname = query.from_user.full_name
        
        if action == "approve":
            approved_users.add(aid)
            save_approved_users()
            await context.bot.send_message(aid, "🎉 **Zaakceptowano!** Wpisz /start.", parse_mode="Markdown")
            await query.edit_message_text(f"✅ **ZAAKCEPTOWANO** `{aid}` przez {aname}.")
        elif action == "reject_app":
            if aid in approved_users: approved_users.remove(aid); save_approved_users()
            await context.bot.send_message(aid, "❌ **Odrzucono.**")
            await query.edit_message_text(f"❌ **ODRZUCONO** `{aid}` przez {aname}.")
    except Exception: pass

# -----------------------------------------------------
# VIII. MAIN
# -----------------------------------------------------

def main():
    logger.info("Start...")
    load_config()
    load_approved_users()
    load_ltc_addresses()
    
    global app
    app = Application.builder().token(TOKEN).build()
    
    # Komendy
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("wyplata", wyplata))
    app.add_handler(CommandHandler("setrank", set_rank))
    app.add_handler(CommandHandler("alert", alert))
    
    app.add_handler(CommandHandler("setcommission", set_commission)) 
    app.add_handler(CommandHandler("setpayout", set_payout)) 
    app.add_handler(CommandHandler("setlimits", set_limits))

    # Callbacki
    # NOWA FUNKCJA: Obsługa kliknięcia "ACC/Oczekujące" (pending:)
    app.add_handler(CallbackQueryHandler(pending_code_action, pattern="^pending:"))
    # Zablokowany przycisk "W TRAKCIE"
    app.add_handler(CallbackQueryHandler(none_block_action, pattern="^none_block$"))
    
    # Uaktualniona obsługa akceptacji/odrzucenia - teraz mają 3 argumenty w callback_data
    app.add_handler(CallbackQueryHandler(accept_code, pattern="^accept:"))
    app.add_handler(CallbackQueryHandler(reject_code, pattern="^reject:"))
    
    # Przycisk "cashouter" jest teraz przestarzały, ale zachowujemy handler
    app.add_handler(CallbackQueryHandler(cashouter_cash, pattern="^cashouter:"))
    
    # Reszta callbacków
    app.add_handler(CallbackQueryHandler(button_callback, pattern="^(scam|blik)$"))
    app.add_handler(CallbackQueryHandler(scam_messages, pattern="^messages$"))
    app.add_handler(CallbackQueryHandler(handle_scam_message, pattern="^message[0-9]+$")) 
    app.add_handler(CallbackQueryHandler(scam_links, pattern="^links$")) 
    app.add_handler(CallbackQueryHandler(handle_application, pattern="^apply:"))
    app.add_handler(CallbackQueryHandler(handle_admin_decision, pattern="^approve:"))
    app.add_handler(CallbackQueryHandler(handle_admin_decision, pattern="^reject_app:"))
    
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))
    
    logger.info(Fore.GREEN + "Bot działa!")
    app.run_polling()

if __name__ == "__main__":
    main()