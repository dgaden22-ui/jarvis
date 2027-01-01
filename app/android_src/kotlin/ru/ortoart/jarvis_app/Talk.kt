package ru.ortoart.jarvis_app

/**
 * Слова живого разговора: имя с ошибкой, эхо собственного голоса, «короче», «продолжай», поправки на ходу.
 * Здесь только разбор текста, без Android: те же правила, что в окне на компьютере (barge_v1.js, name_v1.js).
 * В приложении такой же список команд лежит в lib/voice_talk.dart.
 */
object Talk {
    class Word(val w: String, val at: Int, val end: Int)

    /** own — что сказал человек, fresh — сколько в этом слов, которых Джарвис не говорил. */
    class Own(val own: String, val fresh: Int)

    private val WORD = Regex("[a-zа-яё0-9]+", RegexOption.IGNORE_CASE)
    private val NUM = Regex("\\d+|ноль|один|одна|одно|два|две|три|четыре|пять|шесть|семь|восемь|девять|десять|\\S+надцать|" +
        "двадцать|тридцать|сорок|\\S+десят|девяносто|сто|двести|триста|\\S+сот|тысяч\\S*")

    fun split(text: String): List<Word> =
        WORD.findAll(text).map { Word(it.value.lowercase().replace('ё', 'е'), it.range.first, it.range.last + 1) }.toList()

    fun norm(text: String): String = split(text).joinToString(" ") { it.w }

    /** Расстояние Левенштейна. */
    fun dist(a: String, b: String): Int {
        var prev = IntArray(b.length + 1) { it }
        for (i in 1..a.length) {
            val cur = IntArray(b.length + 1)
            cur[0] = i
            for (j in 1..b.length)
                cur[j] = minOf(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + if (a[i - 1] == b[j - 1]) 0 else 1)
            prev = cur
        }
        return prev[b.length]
    }

    /** «проверенных» и «проверены» — одно слово, расслышанное по-разному. */
    fun same(a: String, b: String): Boolean {
        if (a == b || (NUM.matches(a) && NUM.matches(b))) return true
        val n = minOf(a.length, b.length)
        if (n < 4) return false
        if (n >= 5 && a.take(5) == b.take(5)) return true
        val max = if (n >= 7) 2 else 1
        return Math.abs(a.length - b.length) <= max && dist(a, b) <= max
    }

    // ------------------------------------------------------------ имя
    val WAKE = Regex("(^|\\s)(д?ж[аеи]р?в[иы]с\\S*|джарвиз|джарви)(\\s|$)")
    private val NEAR_START = Regex("^(дж|ж|ч|дч|тч|г|дарв)")
    private val NEAR_END = Regex("[сз](а|у|ом|ь)?$")

    /** «чарвис», «джарис», «жарвес» — имя с ошибкой, но не «сервис» и не «Дарвин». */
    fun near(w: String) = w.length in 5..9 && NEAR_START.containsMatchIn(w) && NEAR_END.containsMatchIn(w) && dist(w, "джарвис") <= 2

    fun isName(w: String) = WAKE.containsMatchIn(w) || near(w)

    /** Текст после имени; null — имени в начале нет (перед ним допускаются два слова). */
    fun afterName(text: String): String? {
        val x = split(text).take(3).firstOrNull { isName(it.w) } ?: return null
        return text.substring(x.end).trimStart(' ', ',', '.', '!', '?', ':', ';', '-', '—')
    }

    // ------------------------------------------------------------ эхо
    /** Микрофон слышит и динамик: узнаём подряд идущие слова Джарвиса и убираем их. */
    class Echo {
        private var said = listOf<String>()

        @Synchronized fun say(text: String) { said = (said + split(text).map { it.w }).takeLast(160) }

        @Synchronized fun heard(text: String): Own {
            val ws = split(text)
            val n = ws.size
            if (n == 0 || said.isEmpty()) return Own(text.trim(), n)
            val solid = BooleanArray(n)
            val weak = BooleanArray(n)
            var prev = IntArray(said.size + 1)
            for (i in 0 until n) {
                val cur = IntArray(said.size + 1)
                for (j in said.indices) {
                    if (!same(ws[i].w, said[j])) continue
                    weak[i] = true
                    cur[j + 1] = prev[j] + 1
                    if (cur[j + 1] >= 3) for (k in 0 until cur[j + 1]) solid[i - k] = true       // три слова подряд — точно эхо
                }
                prev = cur
            }
            var i = 1
            while (i < n) {                                     // одно-два плохо расслышанных слова внутри эха — тоже эхо
                if (solid[i] || !solid[i - 1]) { i++; continue }
                var j = i
                while (j < n && !solid[j]) j++
                if (j < n && j - i <= 2) for (k in i until j) solid[k] = true
                i = j
            }
            if (solid.none { it }) {
                if (n <= 4 && weak.all { it }) return Own("", 0)                                 // короткий обрывок его фразы
                return Own(text.trim(), weak.count { !it })
            }
            val parts = mutableListOf<String>()
            var fresh = 0
            i = 0
            while (i < n) {
                if (solid[i]) { i++; continue }
                var j = i
                while (j < n && !solid[j]) j++
                val novel = (i until j).count { !weak[it] }
                if (novel > 0 && (j == n || j - i >= 3)) {                                       // хвост или заметный кусок
                    parts.add(text.substring(ws[i].at, if (j < n) ws[j].at else text.length).trim())
                    fresh += novel
                }
                i = j
            }
            return Own(parts.joinToString(" "), fresh)
        }
    }

    // ------------------------------------------------------------ команды разговора
    private val COMMANDS = linkedMapOf(
        "hush" to Regex("(?:(?:стоп|стой|хватит|отмена|отмени|не надо|замолчи|помолчи|забудь|тихо|достаточно|все|ясно|понятно|понял|ладно|спасибо)\\s?)+"),
        "go" to Regex("продолжай|продолжи|договори|дальше|давай дальше|говори дальше|на чем (?:ты )?остановился"),
        "again" to Regex("повтори|повтори еще раз|еще раз|скажи еще раз|что ты сказал|что ты говоришь|не расслышал|не понял повтори"),
        "slow" to Regex("(?:говори |давай |чуть |немного )*(?:помедленнее|медленнее|не так быстро)"),
        "fast" to Regex("(?:говори |давай |чуть |немного )*(?:побыстрее|быстрее)"),
        "even" to Regex("(?:говори )?(?:с обычной скоростью|обычная скорость|нормальная скорость)"),
        "brief" to Regex("(?:говори |давай |скажи |а )*(?:короче|покороче|кратко|в двух словах)"))
    private val ADD = Regex("^(и|а|но|еще|нет|не|точнее|вернее|то есть|подожди|погоди|добавь|только|кстати|хотя|или|лучше)(\\s|$)")

    const val BRIEF = "Скажи свой последний ответ ещё короче, одной фразой"

    /** Команда разговору: hush, go, again, slow, fast, even, brief; null — обычная фраза. */
    fun command(text: String): String? {
        val t = split(text).map { it.w }.filter { it != "пожалуйста" && !isName(it) }.joinToString(" ")
        return if (t.isEmpty()) null else COMMANDS.entries.firstOrNull { it.value.matches(t) }?.key
    }

    fun isAddition(text: String) = ADD.containsMatchIn(norm(text))

    /**
     * Человек заговорил поверх Джарвиса? [speaking] — Джарвис говорит, иначе ещё думает.
     * [strict] — вокруг шумно, уже ошибались: верим только имени и командам. [near] — в микрофоне слышен голос громче
     * обычного эха динамика: без него обрывки собственной речи Джарвиса сошли бы за вашу фразу.
     */
    fun interrupts(o: Own, speaking: Boolean, strict: Boolean, near: Boolean): Boolean {
        if (o.fresh == 0) return false
        if (afterName(o.own) != null || command(o.own) != null) return true
        if (strict) return false
        val n = split(o.own).size
        return if (speaking) near && o.fresh >= 3 else isAddition(o.own) && n >= 2
    }

    /** Что не дозвучало: начиная с фразы, на которой перебили. [done] — сколько слов уже прозвучало целиком. */
    fun rest(full: String, done: Int): String = split(full).getOrNull(done)?.let { full.substring(it.at).trim() } ?: ""
}
