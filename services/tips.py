"""Har kuni ertalab tasodifiy yuboriladigan eslatmalar (3 tilda)."""

TIPS: list[dict[str, str]] = [
    {
        "uz": "💡 Qanday ishlaydi?\n\nOddiy: platformadan havolani nusxalang → botga yuboring → faylni oling. Tamom!",
        "ru": "💡 Как это работает?\n\nПросто: скопируйте ссылку с платформы → отправьте боту → получите файл. Готово!",
        "en": "💡 How does it work?\n\nSimple: copy the link from the platform → send it to the bot → get your file. Done!",
    },
    {
        "uz": "🚀 Yangilik: yuklab olish endi to'liq avtomatik!\n\nAdmin javobini kutish shart emas — bot faylni bir necha daqiqada o'zi yetkazadi.",
        "ru": "🚀 Новое: скачивание теперь полностью автоматическое!\n\nЖдать ответа админа не нужно — бот сам присылает файл за пару минут.",
        "en": "🚀 New: downloading is now fully automatic!\n\nNo need to wait for an admin — the bot delivers the file in a couple of minutes.",
    },
    {
        "uz": "📥 Qo'llab-quvvatlanadigan platformalar:\n\n• Envato Elements\n• Freepik / Magnific",
        "ru": "📥 Поддерживаемые платформы:\n\n• Envato Elements\n• Freepik / Magnific",
        "en": "📥 Supported platforms:\n\n• Envato Elements\n• Freepik / Magnific",
    },
    {
        "uz": "🎁 Yangi foydalanuvchiga 25 ta bepul kredit beriladi — birinchi yuklashlarni bepul sinab ko'ring!",
        "ru": "🎁 Новым пользователям — 25 бесплатных кредитов. Попробуйте первые загрузки бесплатно!",
        "en": "🎁 New users get 25 free credits — try your first downloads for free!",
    },
    {
        "uz": "💎 Narxlar:\n\n• Magnific / Freepik — 10 kredit\n• Envato Elements — 15 kredit",
        "ru": "💎 Цены:\n\n• Magnific / Freepik — 10 кредитов\n• Envato Elements — 15 кредитов",
        "en": "💎 Prices:\n\n• Magnific / Freepik — 10 credits\n• Envato Elements — 15 credits",
    },
    {
        "uz": "💳 Kreditni karta orqali to'ldirish mumkin: 1$ = 120 kredit = 12 000 so'm. Menyu → 💎 Kredit sotib olish.",
        "ru": "💳 Кредиты можно пополнить картой: 1$ = 120 кредитов = 12 000 сум. Меню → 💎 Купить кредиты.",
        "en": "💳 Top up credits by card: $1 = 120 credits. Menu → 💎 Buy credits.",
    },
    {
        "uz": "🪙 Kripto ham bor: TON yoki USDT orqali to'lov qilib, kredit oling.",
        "ru": "🪙 Есть и крипта: оплатите через TON или USDT и получите кредиты.",
        "en": "🪙 Crypto works too: pay with TON or USDT to get credits.",
    },
    {
        "uz": "💰 Balansingizni bilish uchun /balance buyrug'ini yuboring yoki menyudan 💎 Kreditlar ni bosing.",
        "ru": "💰 Узнать баланс: команда /balance или кнопка 💎 Кредиты в меню.",
        "en": "💰 Check your balance: send /balance or tap 💎 Credits in the menu.",
    },
    {
        "uz": "🌐 Botni 3 tilda ishlatish mumkin: o'zbek, rus, ingliz. Almashtirish: /language.",
        "ru": "🌐 Бот работает на 3 языках: узбекский, русский, английский. Сменить: /language.",
        "en": "🌐 The bot speaks 3 languages: Uzbek, Russian, English. Switch with /language.",
    },
    {
        "uz": "🎬 Magnific'dan faqat rasm va grafik elementlar yuklab olinadi. Premium video havolalari qo'llab-quvvatlanmaydi.",
        "ru": "🎬 С Magnific скачиваются только изображения и графика. Ссылки на premium-видео не поддерживаются.",
        "en": "🎬 From Magnific only images and graphics can be downloaded. Premium video links are not supported.",
    },
    {
        "uz": "🔗 Havolani platformadan to'liq ko'chiring — sahifa manzili to'g'ri bo'lsa, bot uni darhol taniydi.",
        "ru": "🔗 Копируйте ссылку с платформы целиком — если адрес страницы верный, бот сразу его распознаёт.",
        "en": "🔗 Copy the full link from the platform — if the page URL is correct, the bot recognises it instantly.",
    },
    {
        "uz": "📦 Fayl juda katta bo'lsa (50 MB dan ortiq), bot uni fayl o'rniga yuklab olish havolasi ko'rinishida yuboradi.",
        "ru": "📦 Если файл слишком большой (более 50 МБ), бот пришлёт ссылку для скачивания вместо самого файла.",
        "en": "📦 If a file is too large (over 50 MB), the bot sends a download link instead of the file itself.",
    },
    {
        "uz": "⏱ So'rovlar odatda 5–15 daqiqada bajariladi. Ketma-ket yuborishда qisqa kutish (cooldown) bo'ladi.",
        "ru": "⏱ Запросы обычно выполняются за 5–15 минут. При отправке подряд есть небольшая пауза (cooldown).",
        "en": "⏱ Requests are usually done in 5–15 minutes. Sending several in a row triggers a short cooldown.",
    },
    {
        "uz": "❓ Savol yoki muammo bo'lsa — menyudаги 📞 Admin bilan bog'lanish tugmasi orqali yozing.",
        "ru": "❓ Есть вопрос или проблема — напишите через кнопку 📞 Связаться с админом в меню.",
        "en": "❓ Question or problem? Use the 📞 Contact admin button in the menu.",
    },
    {
        "uz": "✨ Bot ustida ishlayapmiz — tez orada yangi platformalar va imkoniyatlar qo'shiladi. Kuzatib boring!",
        "ru": "✨ Мы развиваем бота — скоро новые платформы и возможности. Оставайтесь с нами!",
        "en": "✨ We keep improving the bot — new platforms and features are coming. Stay tuned!",
    },
]
