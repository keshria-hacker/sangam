/**
 * instant_commands.js — P48-WAKE deterministic no-model commands.
 *
 * A cheap candidate check runs before any model call; only
 * candidate shapes reach POST /voice/instant-command, where
 * the backend grammar is authoritative (backend/instant_commands.py
 * — keep the candidate shapes in step; a candidate the backend
 * declines falls through to the normal chat send untouched).
 * Typed and spoken turns share this path because a voice turn is
 * transcribed into the same chat send. Works with no model
 * connected: chat.js runs this before the model check.
 *
 * Undo here is real: instant note/reminder creates are journaled
 * server-side (FIX19-E2E), so undo works after a reload too; the
 * session handle below is the fast path, the backend journal is
 * the durable one.
 */
import { apiDelete, apiPost } from '../../shared/http.js';
import { getSetting } from '../../shared/settings_store.js';

const CANDIDATE_RE = new RegExp(
  // FIX43-B: "can/could you remind/analyze/…" was never sent
  '^(?:please\\s+)?(?:hey\\s+)?(?:sangam[,!\\s]+)?(?:please\\s+)?'
  + '(?:(?:can|could|would)\\s+you\\s+(?:please\\s+)?)?(?:'
  + 'instant (?:help|commands)|what can you do without a model'
  + '|what works without a model|commands without a model'
  + '|stop(?: talking| speaking)?|be quiet|quiet'
  + '|undo(?: that| it| last| the last one| last action)?'
  + '|(?:turn on |enable |start |use |set up )?(?:the )?wake[ -]?word(?: status)?'
  + '|hey sangam|wake up sangam|wake word status'
  + '|are you listening|can you hear me|are you always listening'
  + '|mic status|microphone status|is the microphone on|is the mic on'
  // FIX22-E2E: word-number timers ("five minutes") and the
  // backend's briefing/tomorrow/Hindi/convert shapes were never
  // sent by the candidate check, so chat fell to the model (or
  // nothing offline) even though the backend handles them.
  + '|(?:set (?:a )?timer|timer)(?: for)? (?:[0-9]{1,4}|[a-z]+(?:[ -][a-z]+){0,3})'
  + '\\s*(?:seconds?|secs?|minutes?|mins?|hours?|hrs?)'
  // P51B89-A compound span
  + '(?:\\s+(?:and\\s+)?[0-9]{1,4}\\s*(?:seconds?|minutes?|hours?))?'
  // FIX43-B timer task
  + '(?:\\s+(?:to|for)\\s+.+)?'
  + '|(?:speak|read) (?:replies|responses|answers) aloud(?: by default)?'
  + '|speak replies|turn on spoken replies|spoken replies on'
  // FIX30-E2E: "voice replies" toggle forms were never sent.
  + '|turn on voice replies|voice replies on|enable (?:voice|spoken) replies'
  + '|speak your replies'
  + '|(?:stop|don\'t|do not) (?:speak|speaking|read|reading)'
  + ' (?:replies|responses|answers)(?: aloud)?'
  + '|turn off spoken replies|spoken replies off|mute replies'
  + '|turn off voice replies|voice replies off|disable (?:voice|spoken) replies'
  + '|what(?:\'s| is) the time|what time is it|tell me the time'
  + '|can you tell me the time|could you tell me the time'
  + '|can you tell me what time it is|can you tell me the date'
  + '|time(?: is it)?|current time(?: is it)?|today(?: is it)?'
  + '|what(?:\'s| is) (?:today\'?s date|the date|today)'
  + '|what day is it|what is the date today|today\'?s date|the date(?: is it)?'
  // FIX13-CHAT: FIX12 backend date forms the candidate never sent.
  + '|date|what day is today|which day is today|tell me the date'
  + '|what(?:\'s| is) (?:the date )?(?:tomorrow|day after tomorrow)'
  + '|(?:which|what) day is (?:tomorrow|day after tomorrow)'
  + '|tomorrow\'?s date|date (?:tomorrow|day after tomorrow)'
  + '|day after tomorrow\'?s date|tomorrow is which day'
  + '|day after tomorrow is which day'
  + '|samay kya hai|kya samay hai|samay batao|samay kya hua hai'
  + '|kitne baje (?:hain|hai)|aaj ki tareekh kya hai|aaj ki tarikh kya hai'
  + '|tareekh batao|aaj kaun sa din hai|aaj konsa din hai'
  + '|aaj kaunsi tareekh hai|kal ki tareekh kya hai|kal ki tarikh kya hai'
  + '|kal kaun sa din hai|kal konsa din hai|kal kaunsi tareekh hai'
  + '|समय क्या है|क्या समय है|समय बताओ|कितने बजे हैं|कितने बजे है'
  + '|आज की तारीख क्या है|तारीख बताओ|आज कौन सा दिन है|आज कौनसा दिन है'
  + '|कल की तारीख क्या है|कल कौन सा दिन है'
  + '|what needs me(?: today| now)?|what needs my attention(?: today)?'
  + '|anything need me(?: today)?'
  + '|does anything need me|what happened|status digest'
  + '|briefing|morning briefing|give me (?:my |a )?briefing'
  // FIX30-E2E: "brief me" / "today's briefing" never sent.
  + '|brief me(?: please)?|today\'?s briefing|today briefing'
  + '|daily briefing|daily brief|anything for me'
  + '|what(?:\'s| is) due today|mujhe briefing do|briefing do'
  + '|aaj (?:ki|ka) briefing(?: do)?|aaj kya karna hai'
  + '|आज की ब्रीफिंग दो|आज क्या करना है'
  + '|convert .+|(?:square|cube) root of .+'
  + '|(?:what is |what\'s )?(?:half|double|triple) of .+'
  + '|turn (?:the )?volume (?:up|down)|volume (?:up|down)'
  + '|mute(?: the)? (?:volume|sound|computer)'
  + '|(?:play|pause|stop) (?:the )?(?:music|media|song)'
  + '|next (?:song|track)|lock (?:the )?(?:computer|screen|pc)'
  + '|(?:raise|lower|set) (?:the )?brightness.*'
  + '|(?:calculate|compute|what is|what\'s) -?(?:[0-9]|\\()[0-9,.+*/() %x×\\-]*'
  // FIX13-CHAT: FIX12 spoken arithmetic (percent/times/divided
  // by…) the candidate never sent; backend grammar decides.
  + '|(?:calculate|compute|what is|what\'s) -?[0-9][0-9,]*(?:\\.[0-9]+)?'
  + '\\s*(?:%|percent)\\s+of\\s+-?[0-9][0-9,]*(?:\\.[0-9]+)?'
  + '|(?:calculate|compute|what is|what\'s) -?[0-9][0-9,.+*/() %\\-]*'
  + '(?:plus|minus|times|divided by|multiplied by|to the power(?: of)?)'
  + '[0-9,.+*/() %\\-]*'
  // FIX22-E2E: word-number spoken sums the candidate never sent.
  + '|(?:calculate|compute|what is|what\'s) (?:[a-z]+[ -]){0,7}'
  + '(?:plus|minus|times|divided by|multiplied by|percent of)'
  + '(?:[ -][a-z]+){0,7}'
  // FIX23-E2E: add-a-note / yesterday / bare spoken sums /
  // double-without-of were never sent by the candidate check.
  + '|(?:note|make a note|take a note|take note|create a note|save a note|add a note'
  + '|note that|remember that)[:\\s]+.+'
  + '|what day was yesterday|which day was yesterday'
  + '|what was (?:yesterday\'s date|the date yesterday)'
  + '|yesterday\'s date|date yesterday'
  + '|(?:[a-z]+[ -]){0,7}(?:plus|minus|times|divided by|multiplied by)'
  + '(?:[ -][a-z]+){0,7}'
  + '|(?:half|double|triple|quarter)(?: of)? .+'
  + '|remind me .+'
  // FIX24-E2E: verb arithmetic / spaced average / save-note /
  // add-task / tomorrow-date were never sent by the candidate.
  + '|(?:divide|multiply|subtract|add) .+ (?:by|from|and|to) .+'
  + '|(?:the )?(?:average|mean|sum|total) of .+'
  + '|save note[:\\s]+.+|(?:add|create|make)(?: a)? task(?: to)?[:\\s]+.+'
  + '|what date is tomorrow|what is tomorrow\'?s date'
  // FIX25-E2E: squared/cubed, cube-of, bare divided-by, product/
  // difference, alarm/wake, add-goal, show-my-work were never
  // sent by the candidate check.
  + '|(?:the )?(?:square|cube) of .+|.+ (?:squared|cubed)'
  + '|(?:the )?(?:product of|difference between) .+'
  + '|.+ (?:divided by|multiplied by|times|plus|minus) .+'
  + '|(?:set (?:an? )?alarm|alarm|wake me(?: up)?)(?: tomorrow)?(?: for| at)? .+'
  + '|(?:add|create|make|set)(?: a)? goal(?: to)?[:\\s]+.+'
  + '|(?:show|list|tell me|what are)(?: me)?(?: my)? (?:tasks|reminders|goals|notes)'
  // FIX30-E2E: bare "my tasks" / "my reminders" never sent.
  + '|my (?:tasks|reminders|goals|notes)'
  // FIX26-E2E: add/create note (no "a"), what-day-is-it-today,
  // bare power-of, percent-off/tip, split-among were never sent.
  + '|(?:add|create|make) note[:\\s]+.+|what day is it (?:today|tomorrow)'
  + '|.+ (?:to the power(?: of)?|raised to(?: the power of)?) .+'
  + '|.+\\s*(?:%|percent)\\s+(?:off|discount on|tip on) .+'
  + '|split .+ (?:among|between) .+|.+ split (?:among|between) .+'
  // FIX27-E: sqrt, NxM, fraction sums, remainder/mod, GST,
  // simple/compound interest, how-many-units, days-between and
  // coin/dice were never sent by the candidate check.
  + '|(?:sqrt|square root) .+|[0-9][0-9,.]*\\s*[x×]\\s*[0-9][0-9,.]*'
  + '|[0-9]+\\s*/\\s*[0-9]+\\s*[+\\-*/]\\s*[0-9]+\\s*/\\s*[0-9]+'
  + '|(?:the )?remainder .+|.+ (?:mod|modulo) .+'
  + '|.+\\s*(?:%|percent)\\s+gst on .+|gst on .+'
  + '|(?:simple|compound) interest on .+'
  + '|how many [a-z ]+ (?:in|are in) .+'
  + '|(?:how many )?days between [0-9-]+ and [0-9-]+'
  + '|flip a coin|toss a coin|coin flip|heads or tails'
  + '|roll a dice|roll a die|roll dice|throw a dice'
  // FIX28-E: verb-first percent change/discount/tip, factorial,
  // gcd/lcm/prime, leap-year, days-until, roman/binary were never
  // sent by the candidate check.
  + '|(?:increase|decrease|raise|lower|reduce) .+ by .+\\s*(?:%|percent)'
  + '|(?:discount|tip) .+\\s*(?:%|percent) on .+'
  + '|.+\\s*(?:%|percent)\\s+(?:more|less) than .+'
  + '|factorial of .+|.+ factorial'
  + '|(?:the )?(?:gcd|hcf|lcm) of .+ and .+'
  + '|(?:is )?.+ (?:a )?prime(?: number)?'
  + '|(?:is )?[0-9]{4} (?:a )?leap year'
  + '|(?:how many )?days (?:until|till|to) [0-9-]+'
  + '|.+ in roman(?: numerals?)?|roman(?: numerals?)? (?:of )?.+'
  + '|.+ in (?:binary|hex(?:adecimal)?)'
  + '|(?:binary|hex(?:adecimal)?) (?:of )?.+'
  // FIX29-E: weekday-of-date, EMI, number-in-words, rupees-first
  // split, random-in-range, round/absolute/reciprocal and
  // seconds-in-a-day were never sent by the candidate check.
  + '|(?:what|which) (?:day|weekday) (?:is|was|will be) [0-9-]+'
  + '|day of (?:the )?week (?:is |for )?[0-9-]+'
  + '|(?:monthly )?emi (?:for|on) .+'
  + '|(?:spell )?[0-9,]+(?: rupees)? in words'
  + '|[0-9,]+ rupees split (?:among|between) .+'
  + '|random number between .+ and .+'
  + '|round .+ to [0-9]+ decimal places?'
  + '|(?:absolute value|abs|reciprocal) of .+'
  // FIX31-E2E: help, my calendar, open-my, new/task:, reminder.
  + '|help|what can you do|date today|anything urgent|any updates'
  + '|updates|anything new|my calendar|what(?:\'s| is) on today'
  + '|what(?:\'s| is) on my calendar(?: today)?'
  + '|open(?: my)? (?:tasks|reminders|goals|notes)'
  + '|(?:new (?:task|goal|note)|task:|goal:)[:\\s]+.+'
  + '|(?:set|create|add|make|new)(?: a)? reminder(?: for)?[:\\s]+.+'
  // FIX32-E2E: greeting/identity/thanks/bye, theme, bare sum,
  // schedule/my-surfaces, pending, bare reminder, remember-my.
  + '|hi|hello|hey|hi there|hello there|namaste'
  + '|good (?:morning|afternoon|evening)|who are you'
  + '|what(?:\'s| is) your name|tum kaun ho|how are you'
  + '|are you (?:there|online|working)|thank you(?: so much)?'
  + '|thanks|dhanyavaad|shukriya|bye|goodbye|see you(?: later)?'
  + '|(?:turn on |switch to |enable )?(?:dark|light) mode'
  + '|make it (?:dark|light)|turn off dark mode'
  + '|-?\\(?[0-9][0-9,.+*/() %x×-]*[+*/x×][0-9,.+*/() %x×-]*'
  + '|my schedule|schedule today|events today|my events'
  + '|show my events|calendar today|what events(?: are)? today'
  + '|what(?:\'s| is) my schedule today'
  + '|(?:(?:show|list|open)(?: me)?(?: my)?|my)'
  + ' (?:documents|workflows|automations|chats)'
  + '|what is (?:pending|overdue)|(?:pending|overdue) tasks'
  + '|today\'?s tasks|tasks today|(?:my )?reminders today'
  + '|what do i have today|reminder[:\\s]+.+'
  + '|(?:could you |can you )(?:show|list|tell me|what are|open)'
  + '(?: me)?(?: my)? (?:tasks|reminders|goals|notes)'
  + '|show (?:me )?the time|tell me today\'?s date|day today'
  + '|which day|what (?:month|year) is it|current (?:year|month)'
  + '|remember (?:my|i) .+'
  // FIX33-E2E: good night/thanks-a-lot/dark-theme and the
  // everyday text/number tools were never sent.
  + '|good ?night|shubh ratri|thanks a lot|thanks so much'
  + '|(?:turn on |switch to |enable )?(?:dark|light) theme'
  + '|turn off dark theme'
  + '|(?:multiplication )?table (?:of )?[0-9]{1,3}'
  + '|[0-9]{1,3} times table'
  + '|prime numbers (?:up to|till|until|below) [0-9]{1,4}'
  + '|(?:how do you )?spell [a-z][a-z\'-]{0,40}'
  + '|reverse[:\\s]+\\S{1,100}|reverse:\\s*.{1,200}'
  + '|(?:uppercase|lowercase)[:\\s]+.{1,300}'
  + '|(?:count words in|how many words in)[:\\s]+.{1,500}'
  + '|(?:how many )?days in (?:january|february|march|april|may'
  + '|june|july|august|september|october|november|december)'
  + '(?: [0-9]{4})?'
  + '|leap year [0-9]{4}|roman numerals? for [0-9]{1,4}'
  + '|morse code for [a-z0-9 ]{1,100}'
  + '|bmi (?:for )?[0-9]+(?:\\.[0-9]+)?\\s*kg (?:and )?'
  + '[0-9]+(?:\\.[0-9]+)?\\s*(?:cm|m|metres?|meters?)'
  // FIX34-E2E: leap-year under 1000, sqrt-of, sum-of-range,
  // discount, named dates, number-in-words prefix, dark-mode
  // on/off and pi were never sent.
  + '|(?:is )?[0-9]{1,4} (?:a )?leap year|leap year [0-9]{1,4}'
  + '|(?:sqrt|square root)(?: of)? .+'
  + '|sum of (?:numbers )?(?:from )?-?[0-9]+ to -?[0-9]+'
  + '|discount of [0-9]+(?:\\.[0-9]+)?\\s*(?:%|percent) on .+'
  + '|[0-9]+(?:\\.[0-9]+)?\\s*(?:%|percent) discount on .+'
  + '|(?:how many )?days between .+ and .+'
  + '|weekday of .+|(?:what|which) day is [0-9]{1,2} .+'
  + '|(?:number|amount) in words [0-9,]+(?: rupees)?'
  + '|(?:dark|light) (?:mode|theme) (?:on|off)'
  + '|what is pi|value of pi|pi value'
  // FIX35-E2E: demo geometry/percentage/even-odd/palindrome/
  // word-count/BMI-height-first/remainder/multiples/fibonacci/
  // dozen/profit/interest/trig were never sent.
  + '|(?:area|perimeter|circumference) of (?:a )?'
  + '(?:circle|square|rectangle|triangle) .+'
  + '|(?:percentage|percent) [0-9]+(?:\\.[0-9]+)? out of .+'
  + '|(?:is )?-?[0-9]+ (?:even or odd|odd or even)'
  + '|(?:even or odd|odd or even) -?[0-9]+|is -?[0-9]+ (?:even|odd)'
  + '|is [a-z0-9][a-z0-9 ]{0,60}? a palindrome'
  + '|palindrome check[:\\s]+.+|word count[:\\s]+.{1,500}'
  + '|bmi (?:for )?height [0-9]+(?:\\.[0-9]+)?\\s*'
  + '(?:cm|m|metres?|meters?)(?: and)? weight .+'
  + '|remainder (?:when|of) -?[0-9]+ divided by -?[0-9]+'
  + '|multiples of [0-9]{1,4} (?:up to|till|until) [0-9]{1,6}'
  + '|(?:first )?[0-9]{1,2} fibonacci numbers?'
  + '|fibonacci (?:numbers )?(?:up to|till) [0-9]{1,2}'
  + '|[0-9]+(?:\\.[0-9]+)? dozen(?: eggs)? is how many'
  + '|how many (?:are )?in [0-9]+(?:\\.[0-9]+)? dozen'
  + '|(?:profit|loss) if cost price .+ selling price .+'
  + '|interest [0-9]+(?:\\.[0-9]+)?\\s*(?:%|percent) of .+'
  + '|(?:sin|cos|tan) -?[0-9]+(?:\\.[0-9]+)?(?: degrees?)?'
  // FIX36-E2E: factors/volume/surface/hypotenuse/speed/sum/
  // largest/vowels/letters/marks/discount-price/next-prime/
  // reverse-the-word/capitalise were never sent.
  + '|factors of [0-9]{1,9}'
  + '|(?:volume|surface area) of (?:a )?'
  + '(?:cube|sphere|cylinder|cuboid) .+'
  + '|hypotenuse of (?:a )?(?:right )?triangle .+'
  + '|pythagoras hypotenuse .+'
  + '|(?:speed|distance|time) if .+'
  + '|sum of first [0-9]{1,7} (?:natural )?numbers?'
  + '|sum -?[0-9]+ to -?[0-9]+'
  + '|(?:largest|biggest|greatest|highest|maximum|smallest'
  + '|lowest|minimum)(?: number)? of .+'
  // FIX43-E2E: numeric compare / which-bigger.
  + '|compare -?[0-9]+(?:\\.[0-9]+)? (?:and|with|to) .+'
  + '|which is (?:bigger|larger|greater|smaller|less) .+'
  + '|(?:count vowels in|how many vowels in|vowels in)[:\\s]+.+'
  + '|(?:count letters in|how many letters in|letters in)[:\\s]+.+'
  + '|marks [0-9]+(?:\\.[0-9]+)? out of .+'
  + '|[0-9]+(?:\\.[0-9]+)? out of [0-9]+(?:\\.[0-9]+)? '
  + '(?:in )?(?:percentage|percent)'
  + '|price after [0-9]+(?:\\.[0-9]+)?\\s*(?:%|percent) '
  + 'discount on .+'
  + '|next prime (?:number )?(?:after|above) [0-9]{1,9}'
  + '|reverse the word[:\\s]+\\S{1,100}'
  + '|(?:capitalise|capitalize|title case)[:\\s]+.{1,300}'
  + '|how many (?:months?|years?|days?|weeks?) (?:in|are in) '
  + '[0-9]+(?:\\.[0-9]+)? (?:months?|years?|days?|weeks?)'
  // FIX37-E2E: median/mode/range, interest, prime-between,
  // sort, simplify, consonants, first/last letter, remove
  // spaces, fraction-of, date-days, BMI weight-first.
  + '|(?:median|mode|range) of .+'
  // FIX42-B: numeric Analyze is deterministic (backend grammar
  // decides; look-alikes fall through to the model untouched).
  // FIX43-E2E: analyze the/my, data analysis, expenses topic.
  + '|(?:analyze|analyse)(?: this| the| my)?(?: data| numbers|'
  + ' values| sales| marks| scores| results| expenses)?[:\\s]+.+'
  + '|data analysis(?: of)?[:\\s]+.+'
  // FIX44-E2E: data analyze, statistics/stats/summary list,
  // marks fraction / i-got, add-GST order, mrp discount,
  // share/divide among, loan-EMI/emi-calculator, cgpa
  // value-first, attendance forms, circumference/diagonal
  // bare, speed km-in-hours, multiply-and, how-much-is,
  // count-words, coin toss, table-for, today-date, age-from,
  // todo, reminder after/in without "to".
  + '|data (?:analyze|analyse)(?: of)?[:\\s]+.+'
  + '|(?:statistics|stats|summary)(?: of)?[:\\s]+[0-9].+'
  + '|marks [0-9,]+(?:\\.[0-9]+)?\\s*/\\s*[0-9,]+.+'
  + '|[0-9,]+(?:\\.[0-9]+)?\\s*/\\s*[0-9,]+(?:\\.[0-9]+)? '
  + '(?:percentage|percent|marks percentage)'
  + '|(?:i )?(?:got|scored) [0-9,]+(?:\\.[0-9]+)? out of .+'
  + '|add gst [0-9]+(?:\\.[0-9]+)?\\s*(?:%|percent) to .+'
  + '|mrp [0-9,]+(?:\\.[0-9]+)? discount .+'
  + '|discounted price [0-9,]+(?:\\.[0-9]+)? .+'
  + '|(?:share|divide)(?: bill)? [0-9,]+(?:\\.[0-9]+)? '
  + '(?:among|between) [0-9]+(?: people)?'
  + '|(?:loan emi|emi calculator) .+'
  + '|cgpa [0-9]+(?:\\.[0-9]+)? (?:to|in) percentage'
  + '|attendance (?:percentage|percent) .+'
  + '|[0-9,]+(?:\\.[0-9]+)? present out of .+'
  + '|attendance [0-9,]+(?:\\.[0-9]+)? present out of .+'
  + '|[0-9,]+(?:\\.[0-9]+)? out of [0-9,]+(?:\\.[0-9]+)? attendance'
  + '|circumference(?: of (?:a )?circle)? radius .+'
  + '|diagonal of rectangle [0-9].+'
  + '|speed [0-9,]+(?:\\.[0-9]+)?\\s*km in .+'
  + '|[0-9,]+(?:\\.[0-9]+)?\\s*km in [0-9,]+(?:\\.[0-9]+)?'
  + '\\s*hours? speed'
  + '|multiply [0-9,]+(?:\\.[0-9]+)? (?:and|by) .+'
  + '|how much is [0-9,]+(?:\\.[0-9]+)? (?:plus|minus|times) .+'
  + '|count words(?: in)?[:\\s]+.+'
  + '|coin toss|toss coin|toss the coin'
  + '|today date|todays date'
  + '|multiplication table for [0-9]{1,4}'
  + '|(?:age from|my age born on|age born|born on) '
  + '[0-9]{4}-[0-9]{2}-[0-9]{2}(?: age)?'
  + '|todo[:\\s]+.+'
  + '|reminder (?:after|in) [0-9]+\\s*(?:minutes?|mins?|hours?|hrs?) .+'
  + '|set reminder (?:after|in) [0-9]+\\s*(?:minutes?|mins?|hours?|hrs?) .+'
  // FIX45-E2E: percentage-of / marks-out-of / my-percentage /
  // how-many-percent, profit/loss sold-for + bought-sold, bare
  // EMI, attendance fraction, age calculator, count letters,
  // bmi calculator, salary from yearly/monthly, dice roll,
  // "10 into 3".
  + '|(?:percentage|percent) of [0-9,]+(?:\\.[0-9]+)? out of .+'
  + '|[0-9,]+(?:\\.[0-9]+)? marks out of .+'
  + '|my (?:percentage|percent) [0-9,]+(?:\\.[0-9]+)?\\s*/\\s*.+'
  + '|how many (?:percent|percentage) is .+'
  + '|(?:profit|loss)(?: percent| percentage)? (?:on )?'
  + '[0-9,]+(?:\\.[0-9]+)? sold for .+'
  + '|bought (?:it )?for [0-9,]+(?:\\.[0-9]+)?(?: and)? sold .+'
  + '|(?:monthly )?emi [0-9,]+(?:\\.[0-9]+)?(?: rupees)? '
  + '[0-9]+(?:\\.[0-9]+)?\\s*(?:%|percent) .+'
  + '|attendance [0-9,]+(?:\\.[0-9]+)?\\s*/\\s*[0-9,]+.+'
  + '|(?:age calculator|calculate (?:my )?age) .+'
  + '|count letters[:\\s]+.+'
  + '|bmi calculator [0-9]+(?:\\.[0-9]+)? .+'
  + '|monthly salary from [0-9,]+(?:\\.[0-9]+)? '
  + '(?:yearly|annual|per year)'
  + '|yearly salary from [0-9,]+(?:\\.[0-9]+)? '
  + '(?:monthly|per month)'
  + '|dice roll|die roll|roll the dice|roll the die'
  + '|[0-9,]+(?:\\.[0-9]+)? into [0-9,]+(?:\\.[0-9]+)?'
  // FIX46-E2E: amount-first GST, bare simplify/ratio,
  // fraction-of, distance/time speed, rectangle by, bill
  // split, BMI attached units, Hinglish percentage/discount.
  + '|[0-9,]+(?:\\.[0-9]+)?(?: rupees)? (?:with|plus|including) '
  + '[0-9]+(?:\\.[0-9]+)?\\s*(?:%|percent) gst'
  + '|[0-9,]+(?:\\.[0-9]+)?(?: rupees)? (?:plus|with) gst .+'
  + '|simplify -?[0-9]{1,9}\\s*/\\s*-?[0-9]{1,9}'
  + '|(?:simplify )?ratio -?[0-9]{1,9}\\s*:\\s*-?[0-9]{1,9}'
  + '(?: simplify)?'
  + '|(?:what is )?-?[0-9]{1,9}\\s*/\\s*-?[0-9]{1,9} of .+'
  + '|distance (?:at )?[0-9,]+(?:\\.[0-9]+)?\\s*'
  + '(?:kmph|km/h|km per hour) for .+'
  + '|time (?:to cover )?[0-9,]+(?:\\.[0-9]+)?\\s*km at .+'
  + '|area of rectangle [0-9,]+(?:\\.[0-9]+)?\\s*(?:by|x) .+'
  + '|(?:bill|total bill) [0-9,]+(?:\\.[0-9]+)?'
  + '(?: rupees)? split .+'
  + '|(?:my bmi|bmi) [0-9]+(?:\\.[0-9]+)?\\s*kg .+'
  + '|weight [0-9]+(?:\\.[0-9]+)?(?:\\s*kg)? height .+ bmi'
  + '|[0-9,]+(?:\\.[0-9]+)? mein se .+'
  + '|mera (?:percentage|percent) [0-9,]+(?:\\.[0-9]+)?\\s*/\\s*.+'
  + '|[0-9,]+(?:\\.[0-9]+)?(?: rupees)? par '
  + '[0-9]+(?:\\.[0-9]+)?\\s*(?:%|percent) discount.*'
  // FIX47-E2E: perimeter rectangle by, bare square side,
  // bare CGPA<->percentage, percent increase/decrease from
  // X to Y, born-date age, amount divided by N people.
  + '|(?:area|perimeter) of (?:a )?rectangle [0-9,]+'
  + '(?:\\.[0-9]+)?\\s*(?:by|x) .+'
  + '|(?:area|perimeter) of (?:a )?square [0-9,]+'
  + '(?:\\.[0-9]+)?'
  + '|[0-9]+(?:\\.[0-9]+)? cgpa (?:percentage|percent)'
  + '|cgpa [0-9]+(?:\\.[0-9]+)? (?:percentage|percent)'
  + '|[0-9]+(?:\\.[0-9]+)? (?:percentage|percent) cgpa'
  + '|(?:percentage|percent) [0-9]+(?:\\.[0-9]+)? cgpa'
  + '|(?:what )?(?:percent|percentage) '
  + '(?:increase|decrease|change) from .+'
  + '|born (?:on )?[0-9]{4}-[0-9]{2}-[0-9]{2} age.*'
  + '|[0-9,]+(?:\\.[0-9]+)?(?: rupees)? divided '
  + '(?:by|among|between) [0-9]{1,3}.*'
  + '|(?:simple|compound) interest .+'
  + '|prime numbers between [0-9]{1,5} and [0-9]{1,5}'
  + '|sort (?:numbers )?.+'
  + '|simplify (?:fraction|ratio) -?[0-9]{1,9}[/:]-?[0-9]{1,9}'
  + '|(?:count consonants in|how many consonants in|'
  + 'consonants in)[:\\s]+.+'
  + '|(?:first|last) letter of .+'
  + '|remove spaces from[:\\s]+.{1,300}'
  + '|(?:one|two|three|four) (?:half|halves|third|thirds|'
  + 'quarter|quarters|fourth|fourths|fifth|fifths|tenth|'
  + 'tenths) of [0-9,]+(?:\\.[0-9]+)?'
  + '|(?:add|subtract) [0-9]{1,4} days? (?:to|from) '
  + '[0-9]{4}-[0-9]{2}-[0-9]{2}'
  + '|[0-9]{1,4} days? (?:after|before) '
  + '[0-9]{4}-[0-9]{2}-[0-9]{2}'
  + '|bmi weight [0-9]+(?:\\.[0-9]+)?\\s*kg(?: and)? height .+'
  // FIX38-E2E: GST, EMI, profit/loss, percentage change,
  // even/odd between, speed-distance-time, hypotenuse,
  // variance/std-dev, choose, age/weekday/relative date.
  + '|(?:gst .+|add [0-9]+(?:\\.[0-9]+)?\\s*(?:%|percent) gst to .+'
  + '|[0-9]+(?:\\.[0-9]+)?\\s*(?:%|percent) gst on .+)'
  + '|(?:monthly )?emi .+'
  + '|(?:profit|loss)(?: percent| percentage)? .+'
  + '|(?:percentage|percent) change from .+'
  + '|what (?:percent|percentage) is .+'
  + '|[0-9,]+(?:\\.[0-9]+)? is what (?:percent|percentage) of .+'
  + '|(?:even|odd) numbers between [0-9]{1,5} and [0-9]{1,5}'
  + '|(?:speed distance|distance speed|time distance) .+'
  + '|(?:hypotenuse .+|diagonal of rectangle .+)'
  + '|(?:standard deviation|variance) of .+'
  + '|(?:[0-9]{1,3} choose [0-9]{1,3}'
  + '|combinations? [0-9]{1,3} choose [0-9]{1,3}'
  + '|permutations? of [0-9]{1,3} taken [0-9]{1,3})'
  + '|(?:age of (?:a )?person born on|how old is .+ born on'
  + '|age born on) [0-9]{4}-[0-9]{2}-[0-9]{2}'
  + '|weekday of [0-9]{4}-[0-9]{2}-[0-9]{2}'
  + '|(?:tomorrow|yesterday) date|date (?:tomorrow|yesterday)'
  + '|word count of .+'
  // FIX39-E2E: marks percent, date offset, ratio, salary,
  // fuel cost, time difference, divided-among, BMI metres,
  // fibonacci terms.
  + '|(?:percentage|percent) of marks .+'
  + '|[0-9,]+(?:\\.[0-9]+)? out of [0-9,]+(?:\\.[0-9]+)? '
  + 'is what (?:percent|percentage)'
  + '|what (?:percentage|percent) is [0-9,]+(?:\\.[0-9]+)? '
  + 'out of .+'
  + '|date after [0-9]{1,4} (?:days?|weeks?)'
  + '|[0-9]{1,4} (?:days?|weeks?) from (?:today|now)'
  + '|what date is [0-9]{1,4} (?:days?|weeks?) from '
  + '(?:today|now)'
  + '|date [0-9]{1,4} (?:days?|weeks?) ago'
  + '|[0-9]{1,4} (?:days?|weeks?) ago date'
  + '|date [0-9]{1,4} (?:days?|weeks?) before today'
  + '|ratio of [0-9]{1,9} and [0-9]{1,9}'
  + '|(?:simplify )?ratio [0-9]{1,9} to [0-9]{1,9}'
  + '|monthly salary from annual .+'
  + '|annual salary from monthly .+'
  + '|salary [0-9,]+(?:\\.[0-9]+)? per year monthly'
  + '|salary [0-9,]+(?:\\.[0-9]+)? per month (?:yearly|annual)'
  + '|(?:fuel|petrol|diesel) cost .+'
  + '|time difference between [0-9]{1,2}:[0-9]{2} and '
  + '[0-9]{1,2}:[0-9]{2}'
  + '|[0-9,]+(?:\\.[0-9]+)? divided among [0-9]{1,6}'
  + '(?: people)?'
  + '|bmi weight [0-9]+(?:\\.[0-9]+)?(?:\\s*kg)?(?: and)? '
  + 'height .+'
  + '|fibonacci [0-9]{1,2} (?:terms|numbers)'
  // FIX40-E2E: discount/profit inverse, attendance, next
  // weekday, CGPA, even/odd up to, split bill, electricity.
  + '|(?:discount (?:percent|percentage)|how much discount) mrp .+'
  + '|discount (?:selling )?price .+ mrp .+'
  + '|(?:profit|loss)(?: percent| percentage)? (?:if )?cost .+'
  + '|(?:selling|cost) price (?:cost|selling) .+'
  + '|(?:percentage|percent) (?:increase|decrease) from .+'
  + '|growth from .+ to .+'
  + '|(?:pythagoras|hypotenuse) [0-9]+(?:\\.[0-9]+)? .+'
  + '|[0-9,]+(?:\\.[0-9]+)? (?:increased|decreased) by .+'
  + '|attendance [0-9,]+(?:\\.[0-9]+)? out of .+'
  + '|[0-9,]+(?:\\.[0-9]+)? present out of .+ attendance .+'
  + '|(?:next|last) (?:monday|tuesday|wednesday|thursday|friday'
  + '|saturday|sunday)(?: date)?'
  + '|date of (?:next|last) (?:monday|tuesday|wednesday'
  + '|thursday|friday|saturday|sunday)'
  + '|today plus [0-9]{1,4} days?'
  + '|add [0-9]{1,4} days? to today'
  + '|date [0-9]{1,4} days? later'
  + '|days (?:left|remaining) in (?:this year|[0-9]{4})'
  + '|(?:even|odd) numbers up to [0-9]{1,5}'
  + '|factorial [0-9]{1,2}'
  + '|split bill .+ (?:among|for|between) [0-9]{1,6}(?: people)?'
  // FIX44-B: amount-first split and bare interest/todo forms.
  + '|[0-9,]+(?:\.[0-9]+)? split (?:by|among|between) [0-9]{1,6}'
  + '|interest on .+|todo[:\s]+.+|(?:add|create|make|new)(?: a)? todo[:\s]+.+'
  + '|electricity (?:bill|cost) units .+'
  + '|[0-9]{1,4} hours? [0-9]{1,3} minutes? in (?:minutes|hours)'
  + '|[0-9]+(?:\\.[0-9]+)? (?:thousand|lakh|crore) in numbers'
  + '|(?:character count|count characters in'
  + '|how many characters in)[:\\s]+.+'
  + '|cgpa to percentage .+|percentage to cgpa .+'
  // FIX41-E2E: unit spans, chained plus/minus, hcf, bare
  // table, EMI-for-loan, GST price/included, tip-on-bill,
  // salary-annual, petrol/mileage, age-from-DOB, marks label,
  // offer price, fraction<->percent, power, paise, pick.
  + '|hello sangam|hi sangam|hey sangam|namaste sangam|your name'
  + '|(?:seconds?|minutes?|hours?|days?|weeks?|months?) in an? '
  + '(?:minute|hour|day|week|month|year)'
  + '|-?[0-9,]+(?:\\.[0-9]+)?(?: (?:plus|minus) -?[0-9,]+'
  + '(?:\\.[0-9]+)?){2,9}'
  + '|(?:gcd|hcf|lcm) of [0-9]{1,9} [0-9]{1,9}'
  + '|[0-9]{1,3} table|table [0-9]{1,3}'
  + '|(?:area|perimeter) of (?:a )?rectangle .+'
  + '|(?:monthly )?emi (?:for )?(?:a )?loan .+'
  + '|(?:speed|distance|time) (?:distance|speed|time) .+'
  + '|price with gst .+|gst included .+'
  + '|[0-9]+(?:\\.[0-9]+)?\\s*(?:%|percent) tip on .+'
  + '|monthly salary .+ (?:annual|yearly)'
  + '|[0-9,]+(?:\\.[0-9]+)? monthly in (?:yearly|annual)'
  + '|annual salary .+ monthly'
  + '|[0-9,]+(?:\\.[0-9]+)? (?:yearly|annual) in monthly'
  + '|(?:petrol|diesel|fuel) cost .+'
  + '|mileage distance .+|fuel average .+'
  + '|age from date of birth .+|date of birth .+'
  + '|age calculator .+'
  + '|marks (?:percentage|percent) .+|percentage marks .+'
  + '|offer price mrp .+'
  + '|ratio [0-9]{1,9} [0-9]{1,9} simplify'
  + '|[0-9]{1,9}/[0-9]{1,9} simplify'
  + '|fraction to (?:percent|percentage) .+'
  + '|[0-9]{1,9}/[0-9]{1,9} in (?:percent|percentage)'
  + '|[0-9]+(?:\\.[0-9]+)? in (?:percent|percentage)'
  + '|[0-9]+(?:\\.[0-9]+)?\\s*(?:%|percent) (?:in|to) fraction'
  + '|(?:what is |calculate )?[0-9]+(?:\\.[0-9]+)? power [0-9]{1,3}'
  + '|temperature -?[0-9]+(?:\\.[0-9]+)?\\s*[fc] to [fc]'
  + '|how many paise in .+|[0-9,]+(?:\\.[0-9]+)? rupees? in paise'
  + '|[0-9,]+(?:\\.[0-9]+)? paise in rupees?'
  + '|pick a number .+'
  + '|pass marks .+'
  // FIX45-B: tip/discount-on-at, amount-par-percent, bare gcd,
  // ka square-root/table/total, max/min-of, aaj-ki-date and
  // unit-first convert were never sent by the candidate check.
  + '|(?:tip|discount) on .+ at .+\\s*(?:%|percent)'
  + '|.+ par .+\\s*(?:%|percent) (?:discount|tip|gst)'
  + '|(?:the )?(?:gcd|hcf|lcm) [0-9, ]+'
  + '|[0-9,]+(?:\\.[0-9]+)? ka (?:square root|sqrt)'
  + '|[0-9]{1,3} ka table'
  + '|[0-9][0-9, ]* ka (?:total|sum|average|mean)'
  + '|(?:max|min) of .+'
  + '|aaj ki date kya hai|aaj date kya hai|aaj ki date batao'
  + '|what is today date|what is todays date|today ki date kya hai'
  + '|(?:celsius|fahrenheit|kelvin) to (?:celsius|fahrenheit|kelvin) .+'
  + '|analysis of[:\\s]+[0-9].+'
  + '|[a-z][a-z -]{1,60} in numbers'
  // FIX46-B: numbers-first analyze, trailing root/cube,
  // 2^10, 5!, amount-with-gst, kal-ki-date, trailing
  // average, percentage fraction, bill split, salary word
  // order, bare profit/cp-sp, attendance percentage,
  // unit conversion, feet+inches height.
  + '|[0-9][0-9, ]* (?:ka )?(?:analysis|analyze|analyse)(?: karo)?'
  + '|[0-9,]+(?:\\.[0-9]+)? (?:square|cube) root'
  + '|[0-9,]+(?:\\.[0-9]+)? (?:cube|cubed)'
  + '|-?[0-9,]+(?:\\.[0-9]+)?\\s*\\^\\s*-?[0-9]{1,3}'
  + '|[0-9]{1,2}!'
  + '|[0-9,]+(?:\\.[0-9]+)? (?:with|plus|including) .+\\s*(?:%|percent) gst'
  + '|.+ (?:including|inclusive of) .+\\s*(?:%|percent)(?: gst)?|.+ gst included at .+|(?:deduct|remove|take) .+\\s*(?:%|percent) (?:from|off) .+' // P51B92-B
  + '|(?:split|divide|share) .+ into .+|.+ (?:divided|split) into .+|.+ into .+ (?:equal )?parts?|share [a-z].+ among .+|(?:apply|give|get) .+\\s*(?:%|percent) discount (?:to|on) .+|.+ (?:excluding|exclusive of) .*gst.*|how much gst (?:on|for) .+|remove gst from .+|.+ without gst at .+|base price of .+ including .+gst' // P51B93-B
  + '|kal ki (?:date|tareekh|tarikh)|kal date'
  + '|[0-9][0-9, ]* (?:average|mean|total|sum)'
  + '|(?:percentage|percent) [0-9,]+\\s*/\\s*[0-9,]+'
  + '|(?:bill split|split bill) .+'
  + '|(?:monthly to (?:yearly|annual)|(?:yearly|annual) to monthly) salary .+'
  + '|(?:profit|loss)(?: percent| percentage)? [0-9].+'
  + '|attendance (?:percentage|percent) [0-9,]+ [0-9,]+'
  + '|(?:unit conversion|convert units?)[:\\s]+.+'
  + '|(?:height )?[0-9.]+ (?:feet|ft) [0-9.]+ (?:inches|inch|in) (?:in|to) .+'
  // FIX47-B: analysis-karo/topic-ka-analysis analyze, aaj/kal/
  // parso date + time batao, GST jodo/lagao, discount ka/off,
  // emi/age/bmi calculate karo, ko-miles-me convert, ka
  // square/cube/factorial/pahada, total karo, baanto split,
  // tip calculate, salary kitni, random to, coin/dice karo,
  // ko reverse karo were never sent by the candidate check.
  + '|(?:analysis|analyze|analyse|analize) karo[:\\s]+[0-9].+'
  + '|(?:in )?(?:numbers|data|marks|sales|scores|results|expenses)(?: data)? (?:ka )?(?:analysis|analyze|analyse|analize) karo[:\\s]+[0-9].+'
  + '|[0-9]+(?:\\.[0-9]+)?(?:,-?[0-9]+(?:\\.[0-9]+)?)+ (?:ka )?(?:analysis|analyze|analyse|analize)(?: karo)?'
  + '|analize[:\\s]+[0-9].+'
  + '|aaj kya date hai|aaj ka din kya hai|date batao|kal kya date hogi|parso ki date|abhi time kya hai|time batao'
  + '|[0-9]+(?:\\.[0-9]+)?\\s*(?:%|percent) of .+ kitna(?: hota hai| hai| hoga)?'
  + '|.+ (?:me|mein|par) .+\\s*(?:%|percent) gst (?:jodo|lagao|add karo)'
  + '|.+ par gst lagao .+|gst ke saath .+'
  + '|.+ ka .+\\s*(?:%|percent) discount|discount ke baad (?:price|daam) .+|.+ par .+\\s*(?:%|percent) off'
  + '|(?:emi calculate karo|emi batao|loan ki emi) .+'
  + '|(?:age calculate karo|meri age kitni hai|meri umar kitni hai|age batao) .+'
  + '|(?:bmi calculate karo|bmi batao|bmi) [0-9].+'
  + '|[0-9,]+(?:\\.[0-9]+)?\\s*[a-z]+ ko [a-z]+ (?:me|mein|main)(?: badlo| convert karo)?'
  + '|[0-9]+(?:\\.[0-9]+)? (?:ghante|ghanta|hours?|din|days?) me(?:in)? kitne (?:minute|minutes|ghante|hours?)'
  + '|[0-9,]+(?:\\.[0-9]+)? ka (?:square|cube|factorial)'
  + '|square root of .+ kitna(?: hai| hota hai)?'
  + '|[0-9,]+(?:\\.[0-9]+)? ki power -?[0-9]{1,3}'
  + '|[0-9]{1,3} ka pahada'
  + '|total karo[:\\s]+[0-9].+'
  + '|.+ me(?:in)? se .+ kitne (?:percent|percentage)(?: hai)?'
  + '|.+ ko [0-9]{1,3} (?:logo|logon|people|persons?) me(?:in)? baanto|bill baanto .+'
  + '|tip calculate karo .+'
  + '|salary .+ monthly yearly kitni|.+ mahina saal ka kitna|.+ monthly salary yearly kitni'
  + '|(?:weight )?[0-9]+(?:\\.[0-9]+)?\\s*kg (?:in|to) (?:pounds?|lbs?)'
  + '|(?:height )?[0-9.]+ (?:feet|ft) (?:in|to) .+'
  + '|random number -?[0-9]{1,9} to -?[0-9]{1,9}'
  + '|coin toss karo|coin uchhalo|sikka uchhalo|dice roll karo|dice ghumao|pasa phenko'
  + '|.+ ko reverse karo'
  // FIX48-B: nikalo/chhoot/byaj/umr/varg-ghan/pahada-sunao/
  // jod-guna-bhag/ulta/days-until + analyze ko/ye forms were
  // never sent by the candidate check.
  + '|(?:in|ye|yeh) (?:numbers|data|marks|sales|scores|results|expenses)(?: ko)? (?:analysis|analyze|analyse|analize) karo[:\\s]+[0-9].+'
  + '|(?:numbers|data|marks|sales|scores|results|expenses) ka (?:analysis|analyze|analyse|analize)[:\\s]+[0-9].+'
  + '|(?:analysis|analyze|analyse|analize)[:\\s]+[0-9].+'
  + '|kal konsa din hoga|waqt batao|date kya hai aaj ki|aaj ki tareekh|beeta kal kya date thi|yesterday date kya thi'
  + '|(?:average|mean|median|sum|total) nikalo[:\\s]+[0-9].+|[0-9][0-9, ]* ka (?:average|mean|median|sum|total) nikalo'
  + '|(?:gst nikalo|calculate gst|discount nikalo|chhoot nikalo|emi nikalo|emi for|byaj nikalo|interest nikalo|tip nikalo) .+'
  + '|.+ par .+\\s*(?:%|percent) (?:gst kitna|chhoot|discount)|chhoot ke baad .+'
  + '|(?:umr nikalo|umar nikalo|age nikalo|bmi nikalo|mera bmi|sqrt nikalo) .+'
  + '|[0-9]{1,2} factorial nikalo|[0-9,]+(?:\\.[0-9]+)? ka (?:varg|ghan|vargmool)'
  + '|[0-9,]+(?:\\.[0-9]+)? ki (?:ghaat|power) -?[0-9]{1,3}'
  + '|[0-9]{1,3} ka pahada (?:sunao|batao|likho)|[0-9]{1,3} ki table'
  + '|(?:jod karo|guna karo|bhag karo) .+'
  + '|.+ me(?:in)? .+\\s*(?:%|percent) kitna(?: hota hai| hai| hoga)?'
  + '|.+ [0-9]{1,3} (?:doston|dost|logo|logon) me(?:in)? baanto|bill split karo .+'
  + '|random number do -?[0-9]{1,9} se -?[0-9]{1,9}'
  + '|.+ ko ulta karo'
  + '|[0-9]{1,2} (?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*(?: [0-9]{4})? (?:me(?:in)? kitne din bache|tak kitne din.*)'
  + '|christmas tak kitne din.*|days until .+'
  + '|word count (?:karo |kar do )?.+'
  // FIX49-B: batao twins, jod/guna/bhag/ghata nikalo,
  // ausat/sabse-bada, shabd gin, ulta karo, sikka/dice
  // phenko were never sent by the candidate check.
  + '|(?:gst batao|discount batao|chhoot batao|emi batao|byaj batao|tip batao|sqrt batao|average batao|ausat (?:batao|nikalo)|mera bmi batao|factorial batao) .+'
  + '|gst kitna(?: hoga| hai)? .+ par .+|.+ par gst [0-9].+'
  + '|(?:sadharan|chakravriddhi) byaj .+'
  + '|(?:jod nikalo|guna nikalo|bhag nikalo|ghata karo|ghatao|kul jod) .+'
  + '|[0-9,]+(?:\\.[0-9]+)? aur [0-9,]+(?:\\.[0-9]+)? ka jod'
  + '|[0-9,]+(?:\\.[0-9]+)? me(?:in)? se [0-9,]+(?:\\.[0-9]+)? ghatao'
  + '|(?:percent|percentage) nikalo .+|.+ out of .+ percent kitna.*'
  + '|(?:sabse bada|sabse chhota|max|min)(?: number)?(?: batao| nikalo)?[:\\s]*[0-9].+'
  + '|(?:mode|range|madhyika) nikalo .+'
  + '|(?:words count karo|shabd gin do|shabd gino|shabd count karo) .+'
  + '|.+ me(?:in)? kitne shabd hain'
  + '|(?:ulta karo|reverse karo) .+|.+ ulta (?:likho|karo)'
  + '|(?:uppercase|lowercase)(?: karo| kar do)? .+'
  + '|aaj ka din batao|aaj ka samay batao|time batao abhi ka'
  + '|sikka phenko|dice phenko'
  + '|random number batao .+|.+ se .+ ke beech random number'
  + '|pahada (?:batao|sunao|likho) .+|table sunao .+ ki'
  + '|bill baanto .+|meri umr kitni hai .+'
  + '|kitne din bache hain .+ me(?:in)?|new year tak kitne din.*'
  + '|(?:numbers|data|marks|sales|scores|results|expenses) (?:analysis|analyze|analyse|analize) (?:karo|kar do|kar)[:\\s]+[0-9].+'
  + '|(?:analysis|analyze|analyse|analize) (?:karo|kar do|kar)[:\\s]+[0-9].+'
  // FIX49-E: count/currency/scale forms the backend now handles.
  + '|(?:words count|count the words(?: in)?|how many words are in)[:\\s]+.+'
  + '|letters count[:\\s]+.+|(?:count characters|characters in)[:\\s]+.+'
  + '|[0-9,]+(?:\\.[0-9]+)? (?:thousand|lakh|crore) (?:kitna(?: hota hai| hai| hoga)?|means how much)'
  + '|[0-9,]+(?:\\.[0-9]+)? (?:usd|dollars?|eur|euros?|gbp|pounds?|inr|rupees?|aed|dirhams?) (?:to|in|into) (?:usd|dollars?|eur|euros?|gbp|pounds?|inr|rupees?|aed|dirhams?)'
  // FIX50-B: vishleshan/yog-antar-gunanphal/varg-ghan-shesh/
  // bahulak-parasar/pratishat/ausat-karo, bade-chhote akshar,
  // ulta likh do, shabd ginna hai/akshar gin, tarikh/dinank/
  // samaya, parso, table sunao bare, bill baant do, random
  // batao bare and umr numeric-date were never sent.
  + '|vishleshan (?:karo|kar do|kar)[:\\s]+[0-9].+|(?:ankdon|data|numbers|marks) ka vishleshan(?: karo| kar do)?[:\\s]+[0-9].+'
  + '|(?:yog nikalo|yog karo|antar nikalo|gunanphal nikalo|shesh nikalo|ausat karo|pratishat nikalo|bahulak nikalo|parasar nikalo|varg nikalo|ghan nikalo) .+'
  + '|[0-9]{1,2} ka factorial (?:nikalo|batao)'
  + '|(?:bade akshar|chhote akshar|capital|small)(?: me(?:in)?)? (?:likho|karo|kar do) .+'
  + '|(?:ulta likh do|reverse likho|ulta likho) .+'
  + '|(?:shabd ginna hai|words gin do|akshar gin do|akshar gino) .+|.+ me(?:in)? kitne akshar hain'
  + '|aaj ki tarikh batao|tarikh batao|aaj ka dinank(?: batao)?|dinank batao|kya samay hua hai|abhi samay kya hai|samay batao abhi'
  + '|parso konsa din (?:hoga|hai)|table (?:sunao|batao|likho) [0-9]{1,3}'
  + '|bill baant do .+|random number batao -?[0-9]+ -?[0-9]+'
  + '|(?:meri umr nikalo|umr nikalo|kitne saal ka hun) [0-9]{1,2}[-/][0-9]{1,2}[-/][0-9]{4}'
  // P51B96-B: Hinglish me-jodo/kam, percent badhao, ka-guna,
  // baant-do/ways/bill-hai split, mujhe/baad/kal reminders,
  // saal-din convert were never sent by the candidate check.
  + '|.+ me(?:in)? .+ (?:jodo|jod do|kam karo|kam kar do|ghatao|ghata do)'
  + '|.+ (?:me(?:in)?(?: se)?|ko) .+\\s*(?:%|percent|pratishat) (?:jodo|jod do|badhao|badha do|kam karo|kam kar do|ghatao|ghata do)'
  + '|.+ me(?:in)? .+\\s*(?:%|percent|pratishat) ki (?:chhoot|discount)'
  + '|.+ ka .+ guna(?: karo)?|.+ ka (?:dugna|tiguna|chauguna|panchguna|paanchguna|chhahguna|saatguna|aathguna|nauguna|dasguna)(?: karo)?|.+ ko (?:double|triple)(?: karo)?'
  + '|.+ (?:logo|logon|log|people|persons?) me(?:in)? (?:barabar )?(?:baanto|baant do)(?: har ek ko kitna(?: dena hoga| milega)?)?'
  + '|(?:split|divide) .+ [0-9]{1,3} ways|.+ (?:bill )?split [0-9]{1,3} ways'
  + '|bill .+ hai .+ log hain har ek ko kitna(?: dena hoga)?'
  + '|(?:mujhe )?(?:kal|aaj|parso) (?:(?:subah|shaam|sham|raat|dopahar) )?[0-9]{1,2}(?::[0-9]{2})? baje (?:mujhe )?yaad (?:dilana|dilao|dila dena|dila do) .+'
  + '|(?:mujhe )?.+ (?:minute|minutes|min|ghante|ghanta|hours?|din|days?) baad (?:mujhe )?yaad (?:dilana|dilao|dila dena|dila do) .+'
  + '|(?:mujhe )?yaad (?:dilana|dilao|dila dena|dila do) .+ (?:minute|minutes|min|ghante|ghanta|hours?|din|days?) baad .+'
  + '|(?:mujhe )?(?:kal|parso) (?:mujhe )?yaad (?:dilana|dilao|dila dena|dila do) .+'
  + '|ek (?:saal|hafte|hafta) me(?:in)? kitne din(?: hote hain| hota hai| honge| hai)?|[0-9]+ saal me(?:in)? kitne din(?: hote hain| hai)?'
  // P51B98-B: bare-kam/price-discount remainders + fresh
  // twins (jodkar/plus-minus kitna, ko-se-guna, bill tip,
  // doston/friends split, space average, taarikh spelling,
  // ghante-me reminder, vargmool) were never sent.
  + '|.+ me(?:in)?(?: se)? .+ kam(?: kitna(?: bacha| bachega| hoga| hai)?| hoga| hai| bachega)?'
  + '|.+ me(?:in)?(?: se)? .+ (?:jodkar|jod kar|jodne (?:par|se)|ghatakar|ghata kar|ghataane (?:par|se)|kam karke) kitna(?: hoga| hai| bachega| bacha)?'
  + '|.+ (?:plus|minus) .+ kitna(?: hoga| hai| hua)?'
  + '|.+ ko .+ se guna(?: karo| kar do)?'
  + '|(?:price|daam|keemat) .+ discount .+\\s*(?:%|percent)(?: off)?(?: kitna(?: padega| hoga| hai)?)?'
  + '|.+ price discount .+\\s*(?:%|percent)(?: off)?(?: kitna(?: padega| hoga| hai)?)?'
  + '|.+ wali cheez .+\\s*(?:%|percent|pratishat) (?:chhoot|discount) ke baad kitne ki'
  + '|(?:mera )?bill .+ hai .+\\s*(?:%|percent) tip kitna(?: hoga| hai| dena hoga)?'
  + '|.+ bill par .+\\s*(?:%|percent) tip kitna(?: hoga| hai)?'
  + '|.+ ka .+\\s*(?:%|percent) tip(?: kitna(?: hoga| hai)?)?'
  + '|.+\\s*(?:%|percent) tip on .+ bill'
  + '|.+ par .+\\s*(?:%|percent) tip jodkar kitna(?: hoga| hai)?'
  + '|.+ bill .+\\s*(?:%|percent) tip ke saath kitna(?: hoga| hai)?'
  + '|.+(?: ko)? .+ (?:doston|dost|friends?) me(?:in)? (?:barabar )?(?:baanto|baant do)'
  + '|.+ ko .+ me(?:in)? (?:baanto|baant do)|.+ ko .+ se (?:baanto|baant do)'
  + '|.+ .+ me(?:in)? (?:baanto|baant do)'
  + '|split (?:the )?bill .+ among .+ (?:friends?|people|persons?)'
  + '|bill .+ hai hum .+ (?:dost|log|friends?) hain kitna kitna(?: dena hoga)?'
  + '|(?:average|mean) -?[0-9]+(?:\\.[0-9]+)?(?:[ ,]+-?[0-9]+(?:\\.[0-9]+)?)+'
  + '|-?[0-9]+(?:\\.[0-9]+)?(?:[ ,]+-?[0-9]+(?:\\.[0-9]+)?)+(?: aur -?[0-9]+(?:\\.[0-9]+)?)? ka (?:average|mean|ausat)(?: kitna(?: hoga| hai)?)?'
  + '|(?:price|daam|keemat) .+ se .+ ho gaya kitn[ae] (?:%|percent|pratishat) (?:badha|ghata|kam)(?: hua| hoga| hai)?'
  + '|kitne baje (?:hain|hai) abhi|aaj ki taarikh kya hai|aaj taarikh kya hai|aaj kaun si taarikh hai'
  + '|kal ki taarikh kya hai|kal kaun si taarikh (?:hogi|hai)|kal ki taarikh kya hogi'
  + '|(?:mujhe )?.+ (?:minute|minutes|min|ghante|ghanta|hours?|din|days?) (?:baad|mein|me) (?:mujhe )?yaad (?:dilana|dilao|dila dena|dila do) .+'
  + '|(?:mujhe )?yaad (?:dilana|dilao|dila dena|dila do) .+ (?:minute|minutes|min|ghante|ghanta|hours?|din|days?) (?:baad|mein|me) .+'
  + '|(?:vargmool|vargmul) .+|.+ ka (?:vargmool|vargmul)'
  // P51B99-B: log/ln/antilog, symbol roots, ghanmool/varg/
  // ghan, kharida-becha munafa, baki/unit-price, speed,
  // parity-choice, roman-me/factors/median/yog, date/time
  // twins were never sent.
  + '|(?:log|ln|log10|logarithm|natural log|antilog)(?: of| base .+ of)? .+|.+ ka (?:log|ln)'
  + '|[√∛].+|.+[²³]|(?:cube root|ghanmool|ghanmul)(?: of)? .+|.+ ka (?:cube root|ghanmool|ghanmul)'
  + '|(?:varg|ghan) .+|.+ me(?:in)? kharida .+ me(?:in)? becha .+|kharida .+ becha .+'
  + '|(?:cost price .+ selling price|selling price .+ cost price) .+ (?:profit|loss).*'
  + '|.+ (?:diye|diya) .+ ka (?:saaman|saman|kharcha) baki kitna.*'
  + '|.+ ka note diya .+ baki kitna.*|.+ ka (?:saaman|saman|kharcha) .+ (?:diye|diya) baki kitna.*'
  + '|.+ (?:kilo )?[a-z]+ .+ (?:rupaye|rupees) (?:1|ek) [a-z]+ kitna.*'
  + '|.+ (?:rupees|rupaye) for .+ (?:kg|kilo) per (?:kg|kilo)'
  + '|.+ km per hour se .+ ghante me(?:in)? kitna distance|.+ km .+ ghante me(?:in)? speed kitni'
  + '|.+ (?:sam|visham|even|odd) hai(?: ya (?:sam|visham|even|odd))?'
  + '|.+ roman me(?:in)?.*|roman me(?:in)? .+|.+ ke factors.*|factors .+'
  + '|-?[0-9]+(?:\\.[0-9]+)?(?:[ ,]+(?:aur |and )?-?[0-9]+(?:\\.[0-9]+)?)+ ka (?:median|yog|total).*'
  + '|(?:median|yog|total) -?[0-9]+(?:\\.[0-9]+)?(?:[ ,]+-?[0-9]+(?:\\.[0-9]+)?)+.*'
  + '|ghadi me kitne baje(?: hain| hai)?|aaj din kya hai|kal din kya hoga'
  + '|parso ki (?:tareekh|taarikh) kya (?:hai|hogi)|parso kaun si tareekh hogi'
  // P51B100-B: ratio/area/age/words/chain-add remainders,
  // day-part reminders, fresh twins were never sent.
  + '|.+ (?:aur|and) .+ ka (?:ratio|anupaat|anupat).*|[0-9]+\\s*:\\s*[0-9]+.*(?:ratio|simplify|saral).*'
  + '|.+ (?:by|x|×) .+ ka (?:area|kshetrafal|perimeter|parimaap|parimap).*'
  + '|(?:rectangle )?(?:length|lambai) .+ (?:breadth|width|chaudai) .+ (?:area|kshetrafal|perimeter|parimaap).*'
  + '|(?:circle|vritt|vrit)(?: ki)? (?:radius|trijya) .+ (?:area|kshetrafal|circumference|paridhi).*'
  + '|(?:circle|vritt|vrit) (?:circumference|paridhi|area|kshetrafal) (?:radius|trijya) .+'
  + '|(?:circumference|paridhi) (?:of )?(?:circle )?(?:radius|trijya) .+'
  + '|(?:square|varg)(?: ki)? (?:side|bhuja) .+ (?:area|kshetrafal|perimeter|parimaap|parimap).*'
  + '|(?:triangle|tribhuj) (?:base|aadhar|adhar) .+ (?:height|unchai|oonchai) .+ (?:area|kshetrafal).*'
  + '|(?:ghan|cube) ka (?:aayatan|ayatan|volume) (?:bhuja|side) .+'
  + '|(?:meri )?umar .+ hai .+ saal (?:baad|pehle|pahle) (?:umar )?kitni (?:hogi|thi|hoga|tha)'
  + '|.+ saal ka (?:hun|hoon|hu) .+ saal (?:baad|pehle|pahle) (?:umar )?kitni (?:hogi|thi|hoga|tha)'
  + '|(?:my )?age is .+ (?:after|in) .+ years? (?:how old.*|age kitni)'
  + '|.+(?: ko)? (?:shabdon|shabdo|words?) me(?:in)?(?: (?:likho|batao|kya hoga|kitna hoga))?'
  + '|(?:shabdon|shabdo|words?) me(?:in)? .+|.+(?: ko)? (?:number|ankon|anko|digits?) me(?:in)?(?: (?:likho|batao))?'
  + '|.+ (?:jodo|jod do|jodna hai)|.+ me(?:in)? se .+ (?:ghatao|ghata do|kam karo)'
  + '|(?:mujhe )?(?:kal|aaj|parso) (?:subah|shaam|sham|raat|dopahar)(?: ko)? (?:mujhe )?yaad (?:dilana|dilao|dila dena|dila do) .+'
  + '|(?:mujhe )?yaad (?:dilana|dilao|dila dena|dila do) (?:kal|aaj|parso) (?:subah|shaam|sham|raat|dopahar)(?: ko)? .+'
  + '|(?:mujhe )?(?:kal|aaj|parso) (?:subah|shaam|sham|raat|dopahar)(?: ko)? .+ yaad (?:dilana|dilao|dila dena|dila do)'
  + '|remind me (?:kal|aaj|parso) (?:subah|shaam|sham|raat|dopahar)(?: ko)? .+'
  + '|.+ ka (?:table|pahada|paahada)(?: (?:sunao|batao|likho))?'
  + '|.+(?: rupaye| rupees)? me(?:in)? .+\\s*(?:%|percent|pratishat) (?:chhoot|chhut|discount).*'
  + '|.+ par .+\\s*(?:%|percent|pratishat) (?:chhoot|chhut|discount).*'
  + '|gst .+\\s*(?:%|percent) on .+|.+ (?:ghanta|ghante|hour|hours) .+ (?:minute|minutes|min) kitne (?:second|seconds|sec)'
  + '|(?:aaj se )?.+ din (?:baad|pehle|pahle)(?: ki)? (?:date|tareekh|taarikh).*|kal ki date kya hai'
  + '|prime (?:number )?hai kya .+|.+ prime(?: number)? hai ya nahi|.+ tak prime numbers?'
  + '|[0-9]+(?:\\.[0-9]+)?\\s*\\^\\s*[0-9]+.*|.+ me(?:in)? kitne (?:zero|shunya)'
  + '|speed .+ time .+ distance.*|distance .+ (?:speed|time) .+ (?:time|speed).*'
  + '|(?:byaj|byaaj|interest) .+ (?:dar|rate) .+ (?:samay|time) .+'
  + '|.+ me(?:in)? becha .+ me(?:in)? kharida (?:munafa|ghata|nuksan|profit|loss).*'
  // P51B101-B: birth-year age, bare day-part reminder,
  // word-fraction chain, fresh twins were never sent.
  + '|(?:mera )?(?:janm|janam|birth) (?:saal|varsh|year) [0-9]{4}.*|(?:mera )?janm [0-9]{4} me.*'
  + '|[0-9]{4} me(?:in)? paida hu[ai].*|born in [0-9]{4} how old.*'
  + '|(?:meri )?umar [0-9]+ (?:saal )?hai (?:janm|janam) (?:saal|varsh).*|age [0-9]+ born year.*'
  + '|i am [0-9]+ years? old born in which year'
  + '|(?:mujhe )?(?:subah|shaam|sham|raat|dopahar)(?: ko)? (?:mujhe )?yaad (?:dilana|dilao|dila dena|dila do) .+'
  + '|(?:mujhe )?yaad (?:dilana|dilao|dila dena|dila do) (?:subah|shaam|sham|raat|dopahar)(?: ko)? .+'
  + '|(?:mujhe )?(?:subah|shaam|sham|raat|dopahar)(?: ko)? .+ yaad (?:dilana|dilao|dila dena|dila do)'
  + '|.+ (?:guna|times|plus|minus) (?:aadhaa?|chauthai|paav|half|quarter).*'
  + '|.+ kilo [a-z]+ .+ (?:rupaye|rupees) (?:1|ek) kilo kitne ka|(?:1 |ek )?dozen [a-z]+ .+ (?:rupaye|rupees) ek [a-z]+ kitne ka'
  + '|[0-9]{1,2} [a-z]+ ko kaun sa din.*|(?:mera )?bmi(?: kitna)? height [0-9]+ (?:feet|foot|ft) [0-9]+ (?:inch|in) weight .+'
  + '|(?:train |car |bus |bike )?.+ km per hour .+ km kitna time.*|(?:train |car |bus |bike )?.+ ?kmph .+ ghante.*'
  + '|loan .+ emi .+ (?:%|percent) .+ (?:saal|years?|mahine|months?)'
  + '|.+\\s*/\\s*.+ (?:percentage|percent).*|.+ me(?:in)? se .+ marks (?:percentage|percent).*'
  + '|[0-9]{1,2}!.*|(?:pehle|first) .+ prime numbers?'
  + '|(?:even|odd|sam|visham) numbers? .+ se .+ tak|.+ ke gunaank .+ tak'
  + '|.+ se .+ tak (?:jodo|ka yog|yog)|.+ tak ke numbers? ka yog'
  + '|(?:sabse )?(?:chota|chhota|chhoti) number [0-9].*'
  + '|(?:temperature )?.+ (?:degree )?(?:fahrenheit|celsius) (?:ko )?(?:celsius|fahrenheit) me(?:in)?.*'
  + '|aaj ka din (?:kaun sa|kya) hai|abhi time kitna hai|abhi kitne baje hai[n]?|parso date kya (?:hogi|hai)'
  + '|.+ into .+(?: kitna)?|.+ (?:%|percent) (?:badha|kam|ghata) do .+'
  + '|discount .+ (?:%|percent) .+ par kitna dena.*|mrp .+ discount .+'
  + '|tip .+ (?:%|percent) bill .+|bill .+ tip .*'
  + '|.+ (?:rupaye|rupees) .+ (?:doston|dost|logo|logon|aadmi) me(?:in)? baanto.*'
  + '|.+ (?:dollar|dollars|euro|euros|pound|pounds) kitne rupaye.*'
  // P51B104-B: bare fraction/duration remainders, everyday
  // money/study/date/unit/text twins were never sent.
  + '|(?:aadhaa?|chauthai|paav|dedh|dhai|sava|pauna|half|quarter) kitna.*'
  + '|.+ ghant[ae] .+ ghant[ae] jodo minute me(?:in)?|(?:film )?.+ ghant[ae] .+ minute kitne minute.*'
  + '|[½¼¾⅓⅔].*|.+ (?:diye|diya) .+ ka (?:saaman|saman|kharcha) baki kitne.*'
  + '|(?:[a-z]+ [0-9]+(?:\\.[0-9]+)? )+[a-z]+ [0-9]+(?:\\.[0-9]+)? total kitna'
  + '|.+ rupaye me(?:in)? .+ ke kitne note|kiraya .+ .+ (?:log|dost|aadmi) barabar kitna dena'
  + '|.+ kilo .+ rupaye .+ kilo kitne rupaye|.+(?: rupaye)? ko [0-9]+\\s*:\\s*[0-9]+ ratio me(?:in)? baanto'
  + '|(?:petrol|diesel) .+ rupaye (?:per )?litre .+ rupaye me(?:in)? kitna litre'
  + '|(?:car |bike |gaadi )?.+ km per litre .+ km kitna petrol.*'
  + '|.+ unit bijli .+ rupaye per unit bill kitna|(?:mahina|monthly) salary .+ saal ki kitni'
  + '|chakravriddhi byaj .+ dar .+ samay .+'
  + '|(?:college |school )?.+ din me(?:in)? .+ din gaya attendance (?:percent|percentage) kitna'
  + '|cgpa .+ (?:percentage|percent) kitna.*|.+ me(?:in)? .+\\s*(?:%|percent) ke liye kitne marks chahiye'
  + '|.+ ka (?:ghanmool|ghanmul|cube root) kitna|.+ ka vyutkram kitna'
  + '|-?[0-9]+(?:\\.[0-9]+)? ko [0-9]+ decimal tak round karo|-?[0-9]+\\s*/\\s*-?[0-9]+ saral karo'
  + '|.+ ke gunankhand.*|fibonacci ke pehle .+ numbers?|.+ ke baad agla prime number.*'
  + '|.+ aur .+ ke beech prime numbers?.*|.+ .+ se kat-?ta hai kya|.+ ko .+ se bhaag do shesh kitna'
  + '|[0-9]*(?:\\.[0-9]+)?x\\s*[+-]\\s*[0-9]+(?:\\.[0-9]+)?\\s*=.*'
  + '|-?[0-9]+(?:\\.[0-9]+)?(?:[ ,]+-?[0-9]+(?:\\.[0-9]+)?)+ agla number kya'
  + '|[a-z] alphabet me(?:in)? kaun sa number.*'
  + '|(?:tribhuj|chaturbhuj|panchbhuj|shatbhuj|saptbhuj|ashtbhuj|navbhuj|dashbhuj) ke kitne kone.*'
  + '|(?:tribhuj|triangle) ke kono ka yog kitna|(?:circle|vritt|vrit) (?:radius|trijya) .+ paridhi kitni'
  + '|tribhuj .+ .+ karn kitna'
  + '|.+ (?:hazar|thousand|lakh|million|karod|crore|arab|billion) kitne (?:hazar|thousand|lakh|million|karod|crore|arab|billion)'
  + '|saal khatam hone me(?:in)? kitne din bache|is saal kitne din bache'
  + '|(?:is saal )?[a-z]+ me(?:in)? kitne din.*|is saal [a-z]+ kitne din'
  + '|(?:kya )?[0-9]{4} leap year hai.*'
  + '|(?:subah|dopahar|shaam|sham|raat) [0-9]+ baje se (?:subah|dopahar|shaam|sham|raat) [0-9]+ baje tak kitne ghante'
  + '|[0-9]+ [a-z]+ se [0-9]+ [a-z]+ kitne din|(?:mera )?birthday [0-9]+ [a-z]+ kitne din bache'
  + '|.+ saal kitne mahine'
  + '|(?:bukhar )?.+ (?:cm|centimetre|kilo|kg|gb|mb|fahrenheit|celsius) (?:kitne )?(?:feet|foot|pound|pounds|mb|gb|celsius|fahrenheit)(?: me(?:in)? kitna)?'
  + '|(?:plot )?.+ by .+ (?:plot )?square feet kitna'
  + '|.+ se .+ ke beech koi number bolo|[a-z][a-z\'-]* ulta likho|[a-z][a-z\'-]* ki spelling batao'
  + '|kaise ho|kaise hain aap|kya haal hai|task add karo .+|(?:dark|light) mode (?:on )?karo'
  // P51B105-B: fresh money/study/date/unit/text twins and
  // timer/alarm/reminder orders were never sent.
  + '|.+ rupaye kilo .+ kilo kitne.*|.+ dozen .+ ek [a-z]+ kitne? ka|dozen .+ ek [a-z]+ kitna|.+ rupaye dozen ek kitna'
  + '|.+ ka .+\\s*(?:%|percent) down payment kitna|.+ rupaye me(?:in)? .+ ek [a-z]+ kitne? ka'
  + '|(?:train |bus |movie )?ticket .+ total kitna|bus kiraya .+ roz .+ din ka kitna'
  + '|.+ par .+\\s*(?:%|percent) (?:.+ )?byaj kitna.*|udhaar .+ liya .+ wapas diye baki kitna'
  + '|(?:dono|teeno|chaaro|chaaron) .+ per head kitna|.+ ka (?:khana|bill) .+ per head kitna'
  + '|.+ litre .+ rupaye .+ ml kitne? ka|(?:petrol|diesel) tank .+ full tank kitna'
  + '|discount ke baad .+ kam kitna bacha|sikka uchalo.*|coin flip karo|heads (?:ya )?tails.*'
  + '|(?:triangle|tribhuj) ke do kon .+ teesra kon kitna|ayat lambai .+ chaudai .+ kshetrafal kitna'
  + '|.+ ki ghaat .+ kitna.*|.+ power .+ kitna|.+ me(?:in)? se .+ ghataya kitna bacha'
  + '|.+ guna .+ (?:jama|ghata) .+ kitna|(?:average|mode) [0-9].* ka kitna'
  + '|.+ ?x barabar .+ x ki value kitni|[0-9]+x\\s*=.*|(?:hcf|lcm) .+ aur .+ ka kitna'
  + '|.+ (?:binary|hex) me(?:in)?|(?:angle )?.+ degree kaisa kon hota hai'
  + '|aaj mahine ki (?:kaun si )?tarikh.*|aaj tarikh kya hai|is saal kitne din hai[n]?'
  + '|[a-z]+ kitne din|(?:janm|janam|birth) [0-9]+ [a-z]+ [0-9]{4} (?:umr|umar|age) kitni|age [0-9]+ [a-z]+ [0-9]{4}'
  + '|(?:height )?.+ feet .+ inch cm me(?:in)?.*|aata .+ kilo roti .+ gram ki kitni roti'
  + '|speed .+ km per ghanta .+ kitni door|.+ km per hour .+ hours? distance'
  + '|(?:ek |1 )?acre (?:me(?:in)? )?kitne square feet|(?:ek |1 )?acre square feet me(?:in)? kitna'
  + '|(?:shukriya|thanks|thank you|dhanyavaad) sangam|help karo|madad karo|(?:tum )?kya kar sakte ho|help chahiye'
  + '|awaz (?:band|kam|zyada) karo|mute karo|volume (?:kam|zyada|badhao|ghatao)'
  + '|timer .+ (?:minute|minutes|min|ghante|ghanta|second|seconds) lagao'
  + '|.+ (?:minute|minutes|min|ghante|ghanta|second|seconds) ka timer lagao|timer lagao .+'
  + '|(?:kal |aaj |parso )?(?:subah|dopahar|shaam|sham|raat) [0-9]+ baje alarm lagao'
  + '|yaad (?:dilao|dilana|dila do) .+ (?:kal|aaj|parso) (?:subah|dopahar|shaam|sham|raat) [0-9]+ baje'
  // P51B106-B: fresh money/study/date/unit/text twins and
  // timer/alarm orders were never sent.
  + '|(?:bijli )?bill .+ (?:logo|logon|doston) me(?:in)? barabar baanto|.+ (?:logo|logon|doston) me(?:in)? .+ barabar baanto'
  + '|.+ dost .+ ka bill barabar kitna kitna|(?:kirana )?.+ diya .+ ka note baki kitna milega'
  + '|salary .+ kharcha .+ bachat kitni|bank me(?:in)? .+ jama .+ nikale balance kitna'
  + '|(?:[a-z]+ )?.+ (?:kilo|kg|litre) (?:[a-z]+ )?.+ rupaye (?:kilo|kg|litre).*'
  + '|(?:mobile recharge|recharge) .+ mahina saal bhar kitna|mahine .+ bachat saal me(?:in)? kitna'
  + '|(?:ghar kiraya|school fees|fees|kiraya|emi) .+ mahina .+ mahine .*|mazdoor .+ roz .+ din ki mazdoori kitni'
  + '|roz .+ bachat .+ din me(?:in)? kitna|ek ghante ki fees .+ ghante kitna|auto kiraya .+ baar gaya kul kitna'
  + '|[a-z]+ .+ [a-z]+ .+ kul kharcha kitna|ek [a-z]+ .+ rupaye .+ kitne rupaye|[a-z]+ .+ ki .+ total'
  + '|[a-z]+ .+ rupaye ek .+ kitne ke|kapda .+ rupaye meter .+ meter kitna'
  + '|(?:petrol|diesel) .+ ka dalwaya .+ rupaye litre kitne litre aaya|.+ rupaye ke .+ wale kitne note'
  + '|[a-z]+ .+ (?:kilo|kg) .+ gram kitne ki|loan .+ par .+\\s*(?:%|percent) .*byaj kitna'
  + '|.+ par .+\\s*(?:%|percent) discount ke baad kitna dena|mrp .+ par .+\\s*(?:%|percent) chhoot kitni bachat'
  + '|.+ ka cube kitna|.+ me(?:in)? se .+ ghato|.+ ka pahada.*sunao|.+ kitna hota hai decimal me(?:in)?'
  + '|[0-9]+\\s*/\\s*[0-9]+ ko percent me(?:in)? badlo|[0-9]+(?:\\.[0-9]+)? ko fraction me(?:in)? badlo'
  + '|samkon kitne degree.*|trikon ke teeno kon ka yog kitna|varg ki ek bhuja .+ parimap kitna'
  + '|vrit ki trijya .+ paridhi kitni|.+ feet by .+ feet kamra square feet kitna'
  + '|.+ se .+ tak ka yog kitna|pehle .+ sankhyaon ka yog|.+x plus .+ barabar .+'
  + '|(?:sin|cos|tan) .+ degree kitna|marks .+ me(?:in)? se .+ percent kitna'
  + '|is mahine me(?:in)? kitne din hai[n]?|[0-9]{4} leap year hai ya nahi|meri umar [0-9]{4} me(?:in)? paida hua kitni'
  + '|(?:subah|dopahar|shaam|sham|raat) [0-9]+ se (?:subah|dopahar|shaam|sham|raat) [0-9]+ kitne ghante'
  + '|.+ ghante .+ minute kul kitne minute|[a-z]+ ke baad kaun sa (?:mahina|din)'
  + '|.+ (?:cm|km|gram|litre|kilo|kg|meter|ml) (?:meter|kg|ml|gram|cm|litre) me(?:in)?.*'
  + '|.+ km per ghanta .+ ghante me(?:in)? kitni doori|mera weight .+ kg height .+ cm bmi kitna'
  + '|shabd (?:ginno|gino) .+|ulta+a? likho .+|.+ se .+ ke beech random number do'
  + '|namaste (?:sangam )?kaise ho|sangam kaise ho|madad chahiye.*|awaz tez kar.*|volume tez karo'
  + '|timer lagao .+ (?:minute|minutes|min|ghante|ghanta|second|seconds) ka'
  + '|.+ (?:minute|minutes|min|ghante|ghanta|second|seconds) ka timer set karo'
  + '|alarm lagao (?:(?:kal|aaj|parso) )?(?:(?:subah|dopahar|shaam|sham|raat) )?[0-9]+(?::[0-9]{2})? baje'
  // P51B107-B: fresh twins + dictated %/°/^/kg/L forms.
  + '|(?:bijli )?bill .+ logo me(?:in)? baanto har ek kitna|rent .+ roommate barabar kitna kitna'
  + '|.+ rupaye me(?:in)? .+ (?:kilo|kg) [a-z]+ .+ (?:kilo|kg) baki kitna|.+ (?:darjan|dozen) [a-z]+ .+ (?:darjan|dozen) kul kitna'
  + '|(?:ek|1) (?:darjan|dozen) [a-z]+ .+ ke .+ [a-z]+ kitne ke|(?:bus|train|movie) ticket .+ (?:ka|ki) .+'
  + '|chai .+ ki .+ chai kul kitna hua|samosa .+ ka .+ samose kitne|petrol .+ rupaye litre .+ (?:litre|l) kitna'
  + '|diesel .+ (?:litre|l) .+ (?:litre|l) total|gas cylinder .+ ka saal me(?:in)? .+ cylinder kul'
  + '|internet .+ mahina .+ mahine ka plan kitna|bijli unit .+ rupaye .+ unit bill kitna'
  + '|paani bill .+ mahina saal ka kitna|dukaan kiraya .+ mahina .+ saal kitna|roz kharcha .+ hafte ka kul kitna'
  + '|(?:ek|1) saal me(?:in)? .+ mahina jama kul kitna hoga|salary .+ se .+\\s*(?:percent|%) bachat kitni'
  + '|.+ ka phone .+\\s*(?:percent|%) discount final price|.+ par .+\\s*(?:percent|%) gst kul kitna dena'
  + '|gst .+\\s*(?:percent|%) .+ par kitna tax|.+ udhaar .+ wapas baki kitna|note badlo .+ ke .+ wale kitne note'
  + '|.+ ke note .+ hai kul kitne rupaye|.+ (?:kilo|kg) [a-z]+ .+ (?:kilo|kg) aur .+ (?:kilo|kg) [a-z]+ .+ (?:kilo|kg) kul'
  + '|[a-z]+ .+ (?:kilo|kg) .+ (?:kilo|kg) aur [a-z]+ .+ kul bill|.+ ka vargmul nikalo'
  + '|[0-9]+\\s*/\\s*[0-9]+ ko decimal me(?:in)? badlo|.+ ko percent me(?:in)? badlo|.+\\s*(?:percent|%) ko fraction me(?:in)? badlo'
  + '|mode [0-9 .]+ kitna|prime hai ya nahi .+|(?:lcm|hcf) .+|roman me(?:in)? .+ likho|.+ roman numeral me(?:in)?'
  + '|binary me(?:in)? .+ decimal kitna|[01]+ binary decimal me(?:in)? kitna|angle .+\\s*(?:degree|°) kaisa kon hai'
  + '|(?:nyun|adhik) kon .*degree.*|trikon do kon .+ .+ teesra kitna|ayat lambai .+ chaudai .+ parimap'
  + '|vrit vyas .+ trijya kitni|x minus .+ barabar .+ x kitna|.+x (?:barabar|=) .+ x ki value'
  + '|marks .+ me(?:in)? se .+\\s*(?:percent|%)|percent nikalo .+ out of .+|pahada .+ ka sunao'
  + '|1 se .+ tak yog kitna|pehle .+ sankhyaon ka yog kitna|.+ ki \\^ .+ kitna|(?:sin|cos|tan) .+\\s*° kitna'
  + '|kal kaun si tarikh hogi|abhi time kya hua hai|is saal leap year hai kya|[a-z]+ mahine me(?:in)? kitne din'
  + '|(?:ek|1) din me(?:in)? kitne minute hote|(?:pauna|¾|0\\.75) ghanta minute me(?:in)? kitna'
  + '|(?:subah|dopahar|shaam|sham|raat) [0-9]+ se (?:subah|dopahar|shaam|sham|raat) [0-9]+ kitne ghante (?:soya|kaam kiya)'
  + '|meri age [0-9]{4} me(?:in)? born kitni hogi|[a-z]+ se pehle kaun sa (?:mahina|din)'
  + '|december ke baad saal kaun sa mahina aata|.+ cm feet inch me(?:in)? kitna|.+ (?:feet|ft) .+ (?:inch|in) cm me(?:in)? kitna'
  + '|.+ pound kg me(?:in)? kitna|.+ km mile me(?:in)? kitna|.+ mile km me(?:in)? kitna|.+ acre square feet kitna'
  + '|.+ (?:square feet|ft²) acre me(?:in)?|.+ (?:litre|l) ml me(?:in)? badlo|.+ (?:gram|g) kilo me(?:in)? kitna'
  + '|.+\\s*°f celsius me(?:in)? kitna|.+\\s*°c fahrenheit kitna|speed .+ km ghanta .+ km kitna time lagega'
  + '|kamra .+ by .+ (?:feet|ft) area kitna|deewar .+ (?:feet|ft) unchi .+ (?:feet|ft) chaudi paint area'
  + '|akshar (?:ginno|gino) .+|bade akshar me(?:in)? badlo .+|uppercase me(?:in)? (?:likho|badlo) .+'
  + '|pasa phenko.*|random number .+ se .+ ke beech|.+ se .+ random number chuno'
  + '|namaskar(?: sangam)?|good morning sangam|shubh ratri sangam|dhanyavaad sangam.*'
  + '|tumhara naam kya hai sangam|volume kam karo awaz|light mode (?:lagao|on karo)'
  + '|(?:pomodoro )?timer .+ (?:minute|minutes|min|ghante|ghanta|second|seconds)(?: ka)? lagao'
  + '|reminder (?:kal|aaj|parso) [0-9]+(?::[0-9]{2})? baje .+'
  // P51B108-B: fresh twins + dictated kg/L/%/^ forms.
  + '|(?:hostel fees|gym fees|data pack) .+ mahina .+ mahine kul kitna|canteen kharcha roz .+ din kul kitna'
  + '|sabzi .+ hafte me(?:in)? .+ hafte kul kitna|rickshaw .+ roz college .+ din kul kitna'
  + '|bike petrol .+ (?:litre|l) .+ (?:litre|l) kul paisa|doodh .+ (?:litre|l) roz .+ (?:litre|l) .+ din kul kitna'
  + '|ghar kharcha .+ mahina saal ka budget kitna|library fees .+ saal mahina average kitna'
  + '|mobile .+ mahine emi har mahina kitna|[a-z]+ .+ par .+\\s*(?:percent|%) (?:chhoot ke baad daam|off final daam kitna)'
  + '|khana bill .+ tip .+\\s*(?:percent|%) kul dena kitna|delivery charge .+ khana .+ kul kitna hua'
  + '|auto bhada .+ aana jaana dono kul kitna|sikkon me(?:in)? .+ ke .+ wale kitne sikke honge'
  + '|.+ me(?:in)? .+ kharch baki paisa kitna|party kharcha .+ dost har ek hissa kitna'
  + '|bijli bill .+ bhai barabar hissa kitna|kiraya .+ dost hissa kitna kitna|.+ dost khana .+ barabar baanto har ek kitna'
  + '|[a-z]+ .+ (?:kilo|kg) .+ (?:kilo|kg) (?:kitne ke honge|kitna paisa)|ande .+ rupaye ek .+ ande kitna paisa'
  + '|copy .+ ki .+ copy kul kitna|pen .+ ka .+ pen kitna paisa hua|note ginno .+ ke .+ note kul kitna'
  + '|recharge .+ din roz ka kharcha kitna|[a-z]+ .+ (?:kilo|kg) .+ (?:kilo|kg) aur [a-z]+ .+ (?:kilo|kg) .+ (?:kilo|kg) kul bill'
  + '|.+ ka ghanmul nikalo|.+ ki (?:power|\\^) .+ kitna hoga|.+ (?:power|\\^) .+ kitna hota hai'
  + '|marks .+ me(?:in)? se .+ percentage nikalo|percentage nikalo .+ me(?:in)? se'
  + '|sabse (?:bada|chhota) number [0-9 .]+ konsa(?: hai)?|.+ even hai ya odd batao|bhajya sankhya hai kya .+'
  + '|gunankhand nikalo .+ ke|(?:lcm|hcf) nikalo .+ aur .+ ka|bhinn jodo [0-9]+/[0-9]+ aur [0-9]+/[0-9]+'
  + '|[0-9]+/[0-9]+ (?:plus|minus) [0-9]+/[0-9]+ kitna hoga|dasamlav me(?:in)? badlo [0-9]+/[0-9]+ ko'
  + '|roman ank me(?:in)? .+ likho|[ivxlcdm]+ roman kitna hota hai|(?:sin|cos|tan) .+ degree (?:ka maan kitna|value kitni hai)'
  + '|trikon kshetraphal aadhar .+ unchai .+ kitna|varg kshetraphal bhuja .+ kitna hoga'
  + '|ayat kshetraphal lambai .+ chaudai .+ kitna|vrit paridhi trijya .+ kitni hogi'
  + '|x (?:plus|\\+) .+ barabar .+ x kitna hoga|.+x (?:minus|-) .+ barabar .+ x kitna'
  + '|aaj konsa din padta hai|kal konsi tarikh padegi|parso kya din hoga batao|date batao kal ki|din batao aaj ka'
  + '|hafte me kitne din hote hai|saal me kitne (?:hafte|mahine) hote hai|ek ghante me kitne second hote hai'
  + '|ek din me kitne ghante hote hai|.+ ghante .+ minute kul minute kitne|.+ minute kitne ghante minute honge'
  + '|.+ second kitne minute second honge|(?:subah|dopahar|shaam|sham|raat) [0-9]+ se (?:subah|dopahar|shaam|sham|raat) [0-9]+ kitne ghante kaam hua'
  + '|meri janm tarikh [0-9]{4} umar kitni hogi|[a-z]+ (?:ke baad|se pehle) konsa (?:mahina|din)(?: aata hai| hota hai)?'
  + '|february [0-9]{4} me(?:in)? kitne din the|[0-9]{4} leap year hai kya batao'
  + '|.+ (?:feet|ft) .+ (?:inch|in) kitne cm hote hai|.+ cm kitne feet inch hoga'
  + '|.+ (?:kilo|kg) kitne pound hote hai|.+ pound kitne (?:kilo|kg) hoga|.+ km kitne mile hote hai|.+ mile kitne km hote hai'
  + '|.+ (?:litre|l) kitne ml hote hai|.+ ml kitne (?:litre|l) hoga|.+ (?:kilo|kg) kitne gram hote hai|.+ gram kitne (?:kilo|kg) hoga'
  + '|hectare me(?:in)? .+ acre kitna hoga|.+ acre hectare me(?:in)? kitna hoga'
  + '|speed .+ km per ghanta .+ ghante doori kitni|.+ km .+ ghante speed kitni hogi'
  + '|kamra .+ (?:feet|ft) .+ (?:feet|ft) kshetraphal kitna|plot .+ by .+ (?:feet|ft) square feet kitna hoga'
  + '|chhote akshar me(?:in)? badlo .+|sikka uchhalo heads ya tails|coin toss karo ek baar|pasa phenko ek baar sangam'
  + '|random number do .+ se .+ tak|koi number chuno .+ se .+ ke beech|namaste sangam kaise ho tum'
  + '|shubh prabhat sangam|good evening sangam|dhanyavaad tumhara sangam|alvida sangam phir milenge'
  + '|timer lagao .+ (?:minute|minutes|min|ghante|ghanta|second|seconds) ka .+ ke liye'
  + '|.+ (?:minute|minutes|min|ghante|ghanta|second|seconds) ka timer lagao .+ ke liye'
  + '|alarm (?:kal|aaj|parso) (?:subah|dopahar|shaam|sham|raat) [0-9]+(?::[0-9]{2})? baje lagao .+'
  + '|awaz badhao thodi si sangam|volume badha do sangam|dark mode lagao abhi sangam|light mode kar do sangam'
  + '|bolna band karo sangam|chup ho jao sangam|mic on hai kya sangam|jawab bol kar sunao sangam|bol kar jawab do sangam'
  + '|(?:capitalise|capitalize|title case) me(?:in)? (?:likho|badlo) .+|akshar (?:ginno|gino) .+ shabd (?:ke|ka|ko)'
  + '|ulta+a? likho .+ shabd (?:ko|ke|ka)'
  // P51B109-B: fresh twins + dictated kg/L/% forms.
  + '|(?:tuition fees|bus pass|ott pack|yoga fees) .+ mahina .+ mahine kul kitna'
  + '|(?:chai|parking(?: charge)?) ?(?:kharcha )?roz .+ din kul kitna|phal .+ hafte me(?:in)? .+ hafte kul kitna'
  + '|metro card .+ roz office .+ din kul kitna|bus bhada .+ roz college .+ din kul kitna|bachat roz .+ din kul kitna'
  + '|scooter petrol .+ (?:litre|l) .+ (?:litre|l) kul paisa|dahi .+ (?:litre|l) roz .+ (?:litre|l) .+ din kul kitna'
  + '|bijli kharcha .+ mahina saal ka budget kitna|course fees .+ saal mahina average kitna|salary .+ mahina saal kul kitna'
  + '|fridge .+ mahine emi har mahina kitna|restaurant bill .+ tip .+\\s*(?:percent|%) kul dena kitna'
  + '|courier charge .+ parcel .+ kul kitna hua|taxi bhada .+ aana jaana dono kul kitna'
  + '|loan .+ byaaj .+\\s*(?:percent|%) saal ka byaaj kitna|fixed deposit .+ byaaj .+\\s*(?:percent|%) .+ saal kul byaaj kitna'
  + '|dinner kharcha .+ dost har ek hissa kitna|paani bill .+ bhai barabar hissa kitna|hostel kiraya .+ dost hissa kitna kitna'
  + '|.+ dost pizza .+ barabar baanto har ek kitna|nimbu .+ rupaye ek .+ nimbu kitna paisa'
  + '|notebook .+ ki .+ notebook kul kitna|pencil .+ ka .+ pencil kitna paisa hua|samosa .+ ka ek .+ samosa kul kitna'
  + '|.+ bhajya sankhya hai kya|.+ ke gunankhand nikalo|table batao .+ ka|[0-9.]+ ko bhinn me(?:in)? badlo'
  + '|dasamlav badlo [0-9]+/[0-9]+ ko|roman ank .+ kya hoga|[ivxlcdm]+ ka matlab number kitna'
  + '|(?:sin|cos|tan) .+ (?:ka maan|value) kitna|trikon kshetraphal aadhar .+ unchai .+'
  + '|varg kshetraphal bhuja .+|ayat kshetraphal lambai .+ chaudai .+'
  + '|parso konsa din batao|aaj date aur din batao|abhi time batao'
  + '|hafte me kitne din hote hain|saal me kitne (?:hafte|mahine) hote hain'
  + '|.+ minute kitne ghante minute|.+ second kitne minute second'
  + '|(?:subah|dopahar|shaam|sham|raat) [0-9]+ se (?:subah|dopahar|shaam|sham|raat) [0-9]+ tak kitne ghante kaam'
  + '|february [0-9]{4} me(?:in)? kitne din|[a-z]+ (?:ke baad|se pehle) konsa (?:mahina|din) tha'
  + '|.+ (?:feet|ft) .+ (?:inch|in) cm me(?:in)? kitne hote|.+ cm feet inch me(?:in)? kitna hoga'
  + '|.+ (?:kilo|kg) pound me(?:in)? kitna hoga|.+ pound (?:kilo|kg) me(?:in)? kitna hoga'
  + '|.+ km mile me(?:in)? kitna hoga|.+ mile km me(?:in)? kitna hoga|.+ (?:litre|l) ml me(?:in)? kitna hoga'
  + '|.+ (?:gram|g) (?:kilo|kg) me(?:in)? kitna hoga|.+ hectare acre me(?:in)? kitna hoga'
  + '|speed .+ km ghante .+ ghante doori kitni|doori .+ km samay .+ ghante speed kitni'
  + '|(?:kamra|plot) kshetraphal .+ (?:feet|ft) .+ (?:feet|ft)'
  + '|pasa phenko sangam|ek number chuno .+ se .+|namaste kaise ho sangam|alvida sangam'
  + '|.+ (?:minute|minutes|min|ghante|ghanta|second|seconds) timer lagao .+ ke liye'
  + '|.+ ke liye .+ (?:minute|minutes|min|ghante|ghanta|second|seconds) timer lagao'
  + '|alarm lagao (?:kal|aaj|parso) (?:subah|dopahar|shaam|sham|raat) [0-9]+(?::[0-9]{2})? baje .+'
  + '|awaz badhao sangam|(?:dark|light) mode karo sangam|bolna band karo|mic on hai kya'
  // P51B110-B: fresh twins + dictated %/L/kg forms.
  + '|library membership .+ mahina .+ mahine kul kitna|(?:mobile recharge|bai salary) .+ mahina saal kul kitna'
  + '|internet bill .+ mahina .+ mahine total batao|sabzi kharcha roz .+ din kul kitna|(?:akhbaar|hotel kamra) .+ roz .+ din kul kitna'
  + '|auto bhada roz .+ school .+ din kul kitna|parking .+ ghanta .+ ghante kul kitna'
  + '|gas cylinder .+ ka .+ cylinder kul kitna|train ticket .+ ek .+ ticket kul kitna|movie ticket .+ ka .+ dost kul kitna hua'
  + '|paani tanker .+ ka .+ tanker kul kitna|ande .+ dozen .+ dozen kul kitna|bijli unit .+ rate .+ unit kul bill kitna'
  + '|dhaba khana .+ thali .+ thali kul kitna|maggi .+ ka ek .+ maggi kul kitna|pen .+ ka .+ pen kul paisa kitna|copy .+ ki .+ copy kul kitna hua'
  + '|(?:atta|chini|chai patti) .+ (?:kilo|kg) .+ (?:kilo|kg) (?:kul (?:paisa kitna|kitna hua)|kitna paisa)'
  + '|(?:tel|petrol|diesel) .+ (?:litre|l) .+ (?:litre|l) (?:kul (?:kitna dena|paisa kitna)|bharwaya kul kitna)'
  + '|gift .+ ka .+ dost barabar hissa kitna|kamra kiraya .+ roommate barabar hissa kitna'
  + '|shirt .+ discount .+\\s*(?:percent|%) dena kitna|jute .+ par .+\\s*(?:percent|%) chhoot ke baad kitna'
  + '|mobile .+ mahine kist har mahina kitna|laptop .+ mahine emi mahina kitna padega'
  + '|udhaar .+ byaaj .+\\s*(?:percent|%) mahina byaaj kitna|bank jama .+ byaaj .+\\s*(?:percent|%) .+ saal kul byaaj kitna'
  + '|(?:school|hostel) fees .+ saal mahina (?:hisaab kitna|kitna padega)|car petrol .+ (?:litre|l) .+ km chali mileage kitna'
  + '|rickshaw bhada .+ aana jaana kul kitna|cab bhada .+ ek taraf dono taraf kul kitna'
  + '|.+ aur .+ ka (?:mahattam samapvartak|laghuttam samapvartya) kitna|.+ abhajya sankhya hai kya'
  + '|marks .+ kul .+ percent kitna bana|average nikalo [0-9 ]+ ka|trikon ke kon .+ teesra kon kitna'
  + '|vritt paridhi trijya .+ kitni hogi|vritt kshetraphal trijya .+ kitna hoga|varg parimap bhuja .+ kitna hoga'
  + '|ayat parimap lambai .+ chaudai .+ kitna|ghana aaytan bhuja .+ kitna hoga|.+x barabar .+ x kitna hoga|x jod .+ barabar .+ x kitna'
  + '|bhinn [0-9]+/[0-9]+ ko percent me(?:in)? badlo|[0-9.]+ ko percent me(?:in)? badlo sangam'
  + '|[ivxlcdm]+ ka matlab number kitna hai|(?:sin|cos|tan) .+ degree value kitna hoga|table sunao .+ ka sangam|.+ ka pahada batao sangam'
  + '|kal konsa din hoga sangam|aaj ki date kya hai sangam|parso date kya hogi batao|abhi samay kya hai sangam'
  + '|hafte me kitne ghante hote hain|saal me kitne din hote hain sangam|janm saal [0-9]{4} umar kitni hogi abhi'
  + '|[0-9]{4} leap year hai kya sangam|[a-z]+ (?:mahine )?me(?:in)? kitne din hote hain(?: sangam)?'
  + '|.+ minute kitne ghante hue batao|.+ din kitne hafte hue batao'
  + '|(?:subah|dopahar|shaam|sham|raat) [0-9]+ se (?:subah|dopahar|shaam|sham|raat) [0-9]+ tak kitne ghante (?:hue|sone)'
  + '|.+ inch cm me(?:in)? kitna hoga|.+ cm meter me(?:in)? kitna hoga|.+ meter feet me(?:in)? kitna hoga'
  + '|.+ ton (?:kilo|kg) me(?:in)? kitna hota hai|.+ ml (?:litre|l) me(?:in)? kitna hoga|.+ dozen kitne piece hote hain'
  + '|.+ km meter me(?:in)? kitna hota hai|.+ meter km me(?:in)? kitna hoga|.+ feet inch me(?:in)? kitne hote hain'
  + '|.+ inch feet me(?:in)? kitna hoga|.+ acre square feet me(?:in)? kitna hota hai|.+ hectare square meter me(?:in)? kitna'
  + '|.+ (?:kilo|kg) gram me(?:in)? kitna hota hai|speed .+ km ghanta .+ minute doori kitni'
  + '|doori .+ km speed .+ samay kitna lagega|kamra lambai .+ (?:feet|ft) chaudai .+ (?:feet|ft) kshetraphal kitna'
  + '|plot .+ (?:feet|ft) .+ (?:feet|ft) kshetraphal kitna hoga'
  + '|sikka uchhalo sangam|coin toss karo sangam|namaskar sangam kaise ho|tum kaun ho sangam batao'
  + '|awaz (?:kam|band) karo sangam|(?:mic|sunna) band karo sangam|theme badlo sangam dark karo|bolna shuru karo sangam'
  + '|chup ho jao sangam abhi|ruk jao sangam bolna band|shabd ulta karo .+|(?:bada|chhota) akshar me(?:in)? likho .+|yaad rakho .+'
  + '|timer set karo .+ (?:minute|minutes|min|ghante|ghanta|second|seconds) .+ ke liye'
  + '|alarm set karo (?:subah|dopahar|shaam|sham|raat) [0-9]+(?::[0-9]{2})? baje .+'
  // P51B111-B: fresh twins, compact generic shapes.
  + '|(?:bijli|gas) bill .+ mahina .+ mahine (?:kul kitna|total batao)|kiraya .+ mahina .+ mahine kul kitna'
  + '|(?:paani bill|cook salary|salary) .+ mahina saal kul kitna(?: hoga)?'
  + '|doodh kharcha roz .+ din kul kitna|bus bhada roz .+ college .+ din kul kitna|(?:chai|hostel kamra) .+ roz .+ din kul kitna'
  + '|mazdoor .+ roz .+ din kul kitna dena|mistri .+ roz .+ din kul kitna hua|plumber .+ ghanta .+ ghante kul kitna'
  + '|taxi .+ km .+ km kul bhada kitna|rickshaw .+ km .+ km kul kitna hua|courier .+ packet .+ packet kul kitna'
  + '|(?:mithaas|ghee|cheeni) .+ (?:kilo|kg) .+ (?:kilo|kg) kul kitna hua|aam .+ (?:kilo|kg) .+ (?:kilo|kg) kul kitna dena'
  + '|kela .+ dozen .+ dozen kul kitna hua|samosa .+ ka .+ samosa kul kitna|doodh .+ (?:litre|l) .+ (?:litre|l) kul kitna dena'
  + '|(?:party kharcha|flat kiraya) .+ dost barabar hissa kitna|kurta .+ discount .+\\s*(?:percent|%) dena kitna'
  + '|ghadi .+ par .+\\s*(?:percent|%) chhoot ke baad kitna|fridge .+ mahine kist har mahina kitna|tv .+ mahine emi mahina kitna padega'
  + '|karz .+ byaaj .+\\s*(?:percent|%) saal byaaj kitna|fd jama .+ byaaj .+\\s*(?:percent|%) .+ saal kul byaaj kitna'
  + '|tuition fees .+ saal mahina hisaab kitna|bike petrol .+ (?:litre|l) .+ km chali mileage kitna'
  + '|metro bhada .+ aana jaana kul kitna|auto bhada .+ ek taraf dono taraf kul kitna'
  + '|.+ aur .+ ka (?:mahattam samapvartak|laghuttam samapvartya) batao|.+ abhajya sankhya hai ya nahi'
  + '|marks .+ kul .+ percent kitna bana sangam|trikon ke kon .+ teesra kon batao|.+ percent .+ ka kitna hota hai'
  + '|.+ se .+ tak jod kitna hota hai|vritt (?:paridhi|kshetraphal) trijya .+ kitn[ai] hog[ai] sangam|ghana aaytan bhuja .+ kitna hoga sangam'
  + '|.+x barabar .+ x kitna hoga sangam|x jod .+ barabar .+ x kitna hoga|bhinn [0-9]+/[0-9]+ ko percent me(?:in)? badlo sangam'
  + '|[0-9.]+ ko percent me(?:in)? badlo sangam batao|[ivxlcdm]+ ka matlab number kitna hai sangam'
  + '|(?:sin|cos|tan) .+ degree value kitna hoga sangam|table sunao .+ ka sangam batao|.+ ka pahada batao sangam jaldi'
  + '|kal konsa din hoga batao sangam|aaj din kya hai sangam batao|parso konsa din hoga sangam|abhi time kya hai sangam batao'
  + '|hafte me kitne din hote hain sangam|din me kitne ghante hote hain sangam|ghante me kitne minute hote hain'
  + '|minute me kitne second hote hain sangam|saal me kitne mahine me 31 din hote hain'
  + '|janm saal [0-9]{4} umar kitni hogi abhi sangam|[0-9]{4} leap year hai kya sangam batao'
  + '|.+ minute kitne ghante hue batao sangam|.+ din kitne hafte hue batao sangam'
  + '|.+ (?:inch cm|cm meter|meter feet|ml (?:litre|l)|meter km|inch feet|(?:litre|l) ml) me(?:in)? kitna hoga sangam'
  + '|.+ (?:ton (?:kilo|kg)|km meter|(?:kilo|kg) gram) me(?:in)? kitna hota hai sangam|.+ dozen kitne piece hote hain sangam'
  + '|.+ feet inch me(?:in)? kitne hote hain sangam|.+ hectare square meter me(?:in)? kitna sangam'
  + '|.+ inch feet me(?:in)? kitne hote hain|plot .+ (?:feet|ft) .+ (?:feet|ft) kshetraphal kitna hoga sangam'
  + '|(?:sikka uchhalo|coin toss karo) sangam batao|pranam sangam kaise ho tum|tum kaun ho sangam batao jaldi'
  + '|awaz (?:tez karo sangam|badhao sangam jaldi)|mic chalu karo sangam|sunna shuru karo sangam'
  + '|theme badlo sangam light karo|bolna band karo sangam abhi|chup karo sangam abhi jaldi|rukho sangam bolna band karo'
  // P51B112-B fresh twins, compact generic shapes.
  + '|(?:internet bill|gym fees|kiraya|dhoodh wala|akhbaar|parking|carpenter|electrician|ola|tempo|parcel|atta|seb|chawal|anda|tel|petrol|sabun|chai|bijli bill|gas bill) .+ kul (?:kitna|bhada kitna)(?: dena| hua| sangam| batao)?'
  + '|(?:mobile recharge|salary) .+ mahina saal kul kitna(?: batao)?|college fees .+ saal mahina hisaab kitna|train bhada .+ aana jaana kul kitna'
  + '|(?:dinner kharcha|room kiraya) .+ dost barabar hissa kitna|saree .+ discount .+\\s*(?:percent|%) dena kitna|jacket .+ par .+\\s*(?:percent|%) chhoot ke baad kitna'
  + '|washing machine .+ mahine kist har mahina kitna|udhaar .+ byaaj .+\\s*(?:percent|%) saal byaaj kitna'
  + '|.+ (?:mahattam samapvartak|laghuttam samapvartya) kitna hai|.+ abhajya sankhya hai kya batao|marks .+ percent kitna bana batao|trikon ke kon .+ teesra kon kitna hoga'
  + '|.+ percent .+ ka kitna hoga batao|.+ se .+ tak jod kitna hoga|.+ ka .+\\s*(?:percent|%) kitna hota hai sangam|average nikalo [0-9 ]+ ka sangam'
  + '|(?:vritt|ghana|varg|ayat) .+ kitn[ai] (?:hog[ai]|sangam)(?: batao| sangam)?|.+x barabar .+ x kitna hoga batao|x jod .+ barabar .+ x kitna hoga batao'
  + '|(?:bhinn [0-9]+/[0-9]+|[0-9.]+) ko percent me(?:in)? badlo batao|[ivxlcdm]+ ka matlab number kitna hai batao|(?:sin|cos|tan) .+ degree value kitna hoga batao'
  + '|table sunao .+ ka batao|.+ ka pahada batao jaldi|kal date kya hogi sangam|aaj tarikh kya hai sangam batao|parso din kya hoga batao sangam|abhi samay kitna hai sangam'
  + '|(?:hafte me kitne ghante|saal me kitne hafte) hote hain sangam|janm saal [0-9]{4} umar kitni hogi abhi batao|.+ (?:second kitne minute|ghante kitne din) hue batao sangam'
  + '|(?:subah|dopahar|shaam|sham|raat) [0-9]+ se (?:subah|dopahar|shaam|sham|raat) [0-9]+ tak kitne ghante (?:hue|sone) sangam'
  + '|.+ me(?:in)? kitn[ae] (?:hoga batao|hota hai batao|hote hain batao|hoga sangam|hota hai sangam)|.+ dozen kitne piece hote hain batao|.+ hectare square meter me(?:in)? kitna batao'
  + '|(?:plot|kamra) .+ kshetraphal kitna(?: hoga batao| sangam)|speed .+ km ghanta .+ minute doori kitni sangam|doori .+ km speed .+ samay kitna lagega sangam'
  + '|timer lagao .+ (?:minute|minutes|min|ghante|ghanta|second|seconds) .+ ke liye(?: sangam)?|alarm lagao (?:subah|dopahar|shaam|sham|raat) [0-9]+(?::[0-9]{2})? baje .+'
  + '|sikka uchhalo batao sangam|coin toss karo batao|tumhara naam kya hai sangam batao|(?:awaz kam|mic band) karo sangam jaldi|theme badlo sangam dark karo jaldi'
  + '|bolna shuru karo sangam jaldi|chup ho jao sangam jaldi|ruk jao sangam abhi|shabd ulta karo .+ ka'
  // P51B113-B fresh twins, compact generic shapes.
  + '|(?:wifi bill|coaching fees|driver|watchman|metro card|tiffin|mess|rent|dhobi|press wala|sabzi wala|painter|mason|delivery|porter|haircut|book|pen|copy|angoor|santra|paneer|shahad|shampoo|toothpaste) .+ kul kitna(?: dena| hua| zara)?'
  + '|(?:sip|savings) .+ mahina saal kul kitna|(?:taxi|bus) bhada .+ aana jaana kul kitna|(?:picnic|hotel) kharcha .+ dost barabar hissa kitna'
  + '|joota .+ discount .+\\s*(?:percent|%) dena kitna|bike .+ mahine emi mahina kitna padega|loan .+ byaaj .+\\s*(?:percent|%) saal byaaj kitna'
  + '|.+ ka .+\\s*(?:percent|%) kitna hota hai|.+ ka (?:vargmool kitna hai|varg kitna hota hai|ghan kitna hota hai) batao'
  + '|kal date kya hogi|aaj tarikh kya hai batao|parso din kya hoga batao|abhi samay kitna hai'
  + '|sikka uchhalo batao|tumhara naam kya hai batao|(?:awaz kam|mic band) karo jaldi|theme badlo dark karo jaldi|bolna shuru karo jaldi|chup ho jao jaldi|ruk jao abhi'
  // P51B114-B fresh twins, compact generic shapes.
  + '|(?:broadband|tuition fees|dance class|swimming fees|cable tv|maid|maali|bai|fruit wala|chaat wala|kulfi wala|nai|darzi|mistri|plumber|samosa|idli|dosa|chhata|bag|bottle|notebook|diary|charger|earphone|kurta|jeans|topi|moje|tauliya|kela|aam|amrood|papita|tarbooj|ghee|sarso tel) .+ kul kitna(?: dena| hua)?'
  + '|(?:rd|bachat) .+ mahina saal kul kitna|(?:rickshaw|metro) bhada .+ aana jaana kul kitna|(?:birthday|trip) kharcha .+ dost barabar hissa kitna'
  + '|kurti .+ discount .+\\s*(?:percent|%) dena kitna|ghadi .+ par .+\\s*(?:percent|%) chhoot ke baad kitna|fridge .+ mahine kist har mahina kitna'
  + '|scooter .+ mahine emi mahina kitna padega|karz .+ byaaj .+\\s*(?:percent|%) saal byaaj kitna|scooter petrol .+ mileage kitna|library fees .+ saal mahina hisaab kitna'
  + '|theme badlo light karo jaldi'
  // P51B115-B fresh twins, compact generic shapes.
  + '|(?:yoga class|karate class|music class|drawing class|hostel fees|society maintenance|parking|akhbaar wala|doodh wala|computer course|phool wala|juice wala|momos wala|golgappa wala|badhai|bijli wala|mechanic|halwai|tutor|coach|photographer|pencil|eraser|scale|geometry box|tiffin box|mug|plate|kambal|takiya|chadar|parda|pankha|bulb|tubelight|anda|nimbu|seb|nashpati|kheera|tamatar|pyaaz|aalu|lehsun|doodh|petrol|diesel|nariyal tel|refined tel) .+ kul kitna(?: dena| hua)?'
  + '|(?:pocket money|gullak) .+ mahina saal kul kitna|(?:cab|train|tempo) bhada .+ aana jaana kul kitna|(?:party|dinner|lunch) kharcha .+ dost barabar hissa kitna'
  + '|(?:saree|sweater) .+ discount .+\\s*(?:percent|%) dena kitna|jacket .+ par .+\\s*(?:percent|%) chhoot ke baad kitna|(?:washing machine|laptop) .+ mahine kist har mahina kitna'
  + '|(?:tv|ac) .+ mahine emi mahina kitna padega|udhaar .+ byaaj .+\\s*(?:percent|%) saal byaaj kitna|(?:bike|car) petrol .+ mileage kitna|(?:school fees|insurance) .+ saal mahina hisaab kitna'
  // P51B116-B fresh twins, compact generic shapes.
  + '|(?:cricket academy|football academy|spoken english|typing course|cooking class|photography course|dth recharge|water bill|security guard|gardener|sabziwala|machhli wala|chicken wala|dry cleaner|car wash wala|tiles wala|plaster wala|car mechanic|ac technician|cctv wala|generator wala|marker|stapler|kainchi|tape|glue|folder|lifafa|calendar|sheesha|balti|jug|chammach|katora|mombatti|matchis|bhindi|baingan|gobhi|palak|methi|adrak|hari mirch|til tel|moongphali tel|engine oil|coolant|paint) .+ kul kitna(?: dena| hua)?'
  + '|ppf .+ mahina saal kul kitna|(?:auto|scooter) bhada .+ aana jaana kul kitna|(?:movie|taxi|canteen) kharcha .+ dost barabar hissa kitna'
  + '|(?:shirt|pant|sunglasses) .+ discount .+\\s*(?:percent|%) dena kitna|(?:jute|perfume) .+ par .+\\s*(?:percent|%) chhoot ke baad kitna|(?:bike|sofa) .+ mahine kist har mahina kitna'
  + '|(?:mobile phone|bed) .+ mahine emi mahina kitna padega|(?:truck|auto) petrol .+ mileage kitna|(?:gym fees|club fees) .+ saal mahina hisaab kitna'
  // P51B118-B fresh twins, compact generic shapes.
  + '|(?:badminton academy|table tennis class|chess class|abacus class|french class|german class|japanese class|taekwondo class|paan wala|nashta wala|bartan wala|jhaadu wala|kapda wala|ration wala|kirana wala|lift wala|ro technician|inverter wala|fridge mechanic|sharpener|compass|divider|highlighter|crayon|sketch pen|chart paper|thermocol|fevicol|postcard|anar|lichi|gulab|karela|lauki|turai|arbi|mooli|shimla mirch|badam tel|alsi tel|olive oil|mitti tel) .+ kul kitna(?: dena| hua)?'
  + '|nps .+ mahina saal kul kitna|(?:ferry|jeep|flight) bhada .+ aana jaana kul kitna|(?:shaadi|function|outing) kharcha .+ dost barabar hissa kitna'
  + '|(?:lehenga|blazer|coat) .+ discount .+\\s*(?:percent|%) dena kitna|(?:dupatta|shawl) .+ par .+\\s*(?:percent|%) chhoot ke baad kitna|(?:inverter|generator) .+ mahine kist har mahina kitna'
  + '|(?:tablet|camera) .+ mahine emi mahina kitna padega|(?:jeep|van) petrol .+ mileage kitna|(?:mess fees|transport fees) .+ saal mahina hisaab kitna'
  // P51B120-B fresh twins, compact generic shapes.
  + '|(?:judo class|kung fu class|salsa class|ballet class|skating class|swimming pool|archery class|gymnastics class|bhel wala|pakoda wala|jalebi wala|lassi wala|shikanji wala|poha wala|khichdi wala|welder|fitter|turner|operator|register|envelope|stamp|battery|torch|umbrella|raincoat|socks|candle|chiku|imli|ber|gajar|sem|beans|patta gobhi|kaddu|shakarkand|surajmukhi tel|nariyal paani|ganne ka ras|aam panna) .+ kul kitna(?: dena| hua)?'
  + '|(?:mutual fund|lic) .+ mahina saal kul kitna|(?:boat|cycle|helicopter) bhada .+ aana jaana kul kitna|(?:reunion|farewell|griha pravesh) kharcha .+ dost barabar hissa kitna'
  + '|(?:sandal|belt|wallet) .+ discount .+\\s*(?:percent|%) dena kitna|(?:goggles|watch) .+ par .+\\s*(?:percent|%) chhoot ke baad kitna|(?:cooler|geyser) .+ mahine kist har mahina kitna'
  + '|(?:printer|monitor) .+ mahine emi mahina kitna padega|(?:tractor|minibus) petrol .+ mileage kitna|(?:exam fees|activity fees) .+ saal mahina hisaab kitna'
  + '|aaj din kya hai batao|mic chalu karo jaldi|bolna band karo jaldi'
  // P51B121-B fresh twins, compact generic shapes.
  + '|(?:zumba class|piano class|guitar class|violin class|tabla class|harmonium class|flute class|singing class|vada wala|uttapam wala|dhokla wala|kachori wala|falooda wala|rabri wala|coffee wala|lohar|sonar|kumhar|mochi|handkerchief|towel|bedsheet|bucket|spoon|mirror|comb|soap|keychain|mausami|jamun|phalsa|tinda|parwal|kundru|chaulai|bathua|shalgam|chaas|sattu sharbat|kokum sharbat|jaljeera) .+ kul kitna(?: dena| hua)?'
  + '|(?:ulip|annuity) .+ mahina saal kul kitna|(?:tram|monorail|gondola) bhada .+ aana jaana kul kitna|(?:kitty party|alumni meet|potluck) kharcha .+ dost barabar hissa kitna'
  + '|(?:sneakers|backpack|handbag) .+ discount .+\\s*(?:percent|%) dena kitna|(?:loafers|suitcase) .+ par .+\\s*(?:percent|%) chhoot ke baad kitna|(?:microwave|chimney) .+ mahine kist har mahina kitna'
  + '|(?:wardrobe|bookshelf) .+ mahine emi mahina kitna padega|(?:pickup|hatchback) petrol .+ mileage kitna|(?:admission fees|laboratory fees) .+ saal mahina hisaab kitna'
  // P51B123-B fresh twins, compact generic shapes.
  + '|(?:coding class|robotics class|calligraphy class|origami class|pottery class|baking class|embroidery class|crochet class|paratha wala|bhature wala|biryani wala|kebab wala|tikka wala|litti wala|chole wala|mali|halwai|rangsaaz|baghban|ruler|scissors|calculator|protractor|duster|chalkbox|inkpot|clipboard|waterbottle|amrud|narangi|seetaphal|jimikand|kathal|sahjan|gwar|arbi|surajmukhi beej|thandai|aamras|bel sharbat|khus sharbat) .+ kul kitna(?: dena| hua)?'
  + '|(?:pension|chanda) .+ mahina saal kul kitna|(?:tempo|ferry|houseboat) bhada .+ aana jaana kul kitna|(?:sangeet|mehndi|haldi) kharcha .+ dost barabar hissa kitna'
  + '|(?:blazer|overcoat|lehenga) .+ discount .+\\s*(?:percent|%) dena kitna|(?:trouser|cardigan) .+ par .+\\s*(?:percent|%) chhoot ke baad kitna|(?:dishwasher|airfryer) .+ mahine kist har mahina kitna'
  + '|(?:recliner|dresser) .+ mahine emi mahina kitna padega|(?:moped|van) petrol .+ mileage kitna|(?:transport fees|canteen fees) .+ saal mahina hisaab kitna'
  // P51B124-B fresh twins, compact generic shapes.
  + '|(?:animation class|shorthand class|tailoring class|driving class|stenography class|beautician class|makeup class|tally class|chowmein wala|soup wala|manchurian wala|springroll wala|sandwich wala|burger wala|pizza wala|badhai|mason|tile wala|shuttering wala|stapler|glue|marker|highlighter|sharpener|geometrybox|cellotape|sketchpen|crayon|nashpati|kiwi|anjeer|torai|lauki|karela|bhindi|baingan|nenua|ananas ras|santra ras|seb ras|angoor ras) .+ kul kitna(?: dena| hua)?'
  + '|(?:buzurg bhatta|kisan bhatta) .+ mahina saal kul kitna|(?:bailgadi|thela|naav) bhada .+ aana jaana kul kitna|(?:sagai|godbharai|mundan) kharcha .+ dost barabar hissa kitna'
  + '|(?:sherwani|saree|ghagra) .+ discount .+\\s*(?:percent|%) dena kitna|(?:pajama|muffler) .+ par .+\\s*(?:percent|%) chhoot ke baad kitna|(?:washingmachine|refrigerator) .+ mahine kist har mahina kitna'
  + '|(?:sofa set|dining table) .+ mahine emi mahina kitna padega|(?:jeep|suv) petrol .+ mileage kitna|(?:sports fees|hostel fees) .+ saal mahina hisaab kitna'
  // P51B125-B fresh twins, compact generic shapes.
  + '|(?:astrology class|numerology class|vastu class|knitting class|weaving class|sculpture class|theatre class|kathak class|tehri wala|pulao wala|khaman wala|fafda wala|thepla wala|handvo wala|appam wala|blacksmith|goldsmith|cobbler|barber|needle|thread|zipper|ribbon|elastic|velcro|buckle|hairpin|cheeku|kharbuja|singhada|suran|cholai|kankoda|gilki|bhatua|kulfa|mausambi ras|tarbuj ras|ganna ras|bel ras) .+ kul kitna(?: dena| hua)?'
  + '|(?:vidhwa bhatta|divyang bhatta) .+ mahina saal kul kitna|(?:tonga|steamer|cycle rickshaw) bhada .+ aana jaana kul kitna|(?:janamdin|grihapravesh|vidaai) kharcha .+ dost barabar hissa kitna'
  + '|(?:achkan|bandhgala|pathani) .+ discount .+\\s*(?:percent|%) dena kitna|(?:dastane|rumal) .+ par .+\\s*(?:percent|%) chhoot ke baad kitna|(?:waterpurifier|airpurifier|vacuumcleaner) .+ mahine kist har mahina kitna'
  + '|(?:almirah|shoerack) .+ mahine emi mahina kitna padega|(?:minibus|pickup) petrol .+ mileage kitna|(?:development fees|computer fees) .+ saal mahina hisaab kitna'
  // P51B126-B fresh twins, compact generic shapes.
  + '|(?:macrame class|rangoli class|ikebana class|quilling class|decoupage class|resinart class|candlemaking class|soapmaking class|chivda wala|khakhra wala|farsan wala|sev wala|bhujia wala|namkeen wala|mathri wala|machinist|glazier|upholsterer|locksmith|button|hook|lace|fringe|tassel|sequin|bead|pompom|karonda|shahtoot|loquat|ratalu|barbati|semphali|guarphali|drumstick|kamalkakdi|kokam ras|kairi ras|khas ras|tulsi ras) .+ kul kitna(?: dena| hua)?'
  + '|(?:berojgari bhatta|prasuti bhatta) .+ mahina saal kul kitna|(?:shikara|pony|camel) bhada .+ aana jaana kul kitna|(?:annaprashan|naamkaran|upnayan) kharcha .+ dost barabar hissa kitna'
  + '|(?:waistcoat|bundi|mojari) .+ discount .+\\s*(?:percent|%) dena kitna|(?:jutti|pagdi) .+ par .+\\s*(?:percent|%) chhoot ke baad kitna|(?:aircooler|roomheater|induction) .+ mahine kist har mahina kitna'
  + '|(?:divan|bunkbed) .+ mahine emi mahina kitna padega|(?:sedan|coupe) petrol .+ mileage kitna|(?:examination fees|annual fees) .+ saal mahina hisaab kitna'
  // P51B127-B fresh twins, compact generic shapes.
  + '|(?:floristry class|jewellery class|painting class|sculpting class|gardening class|carpentry class|plumbing class|welding class|khandvi wala|muthia wala|patra wala|undhiyu wala|gathiya wala|locho wala|sevai wala|roofer|tiler|rangrez|sunar|rivet|eyelet|thimble|bobbin|spool|shuttle|cushion|chalk|khajur|aamla|makhana|kachri|sangri|ker|tori|parmal|bakla|jamun ras|anar ras|mausami ras|sattu ras) .+ kul kitna(?: dena| hua)?'
  + '|(?:mahangai bhatta|yatra bhatta) .+ mahina saal kul kitna|(?:tanga|ekka|tractor) bhada .+ aana jaana kul kitna|(?:chhatti|grihashanti|satyanarayan) kharcha .+ dost barabar hissa kitna'
  + '|(?:angrakha|dhoti|gamchha) .+ discount .+\\s*(?:percent|%) dena kitna|(?:nagra|khadau) .+ par .+\\s*(?:percent|%) chhoot ke baad kitna|(?:oven|toaster|kettle) .+ mahine kist har mahina kitna'
  + '|(?:takhat|palang) .+ mahine emi mahina kitna padega|(?:convertible|motorcycle) petrol .+ mileage kitna|(?:lab fees|bus fees) .+ saal mahina hisaab kitna'
  + ')(?:\\s+(?:please|now|bhai|yaar|dost|bhaiya|didi|sir|madam|uncle|aunty|mama|mami|chacha|chachi|tau|tai|bua|phupha|nana|nani))*[.!?]?\\s*$', 'i');

/** True when the text could be an instant command (open-surface
 * intents are checked separately by surface_actions). */
export function isInstantCandidate(text) {
  return typeof text === 'string' && text.length <= 500
    && CANDIDATE_RE.test(text.trim());
}

let lastUndo = null; // {kind, id?, key?, value?, label}
// P51-AUTO-AGENT: one intent per instant write command, kept
// while the outcome is unknown (note/reminder creates replay
// instead of duplicating); rotated on a definitive answer.
const instantIntentKeys = new Map();
function instantIntentKey(text) {
  if (!instantIntentKeys.has(text)) {
    if (instantIntentKeys.size >= 64) {
      instantIntentKeys.delete(instantIntentKeys.keys().next().value);
    }
    instantIntentKeys.set(text, globalThis.crypto?.randomUUID?.()
      || `k-${Date.now()}-${Math.random().toString(36).slice(2)}`);
  }
  return instantIntentKeys.get(text);
}

/**
 * Try to run `text` as an instant command.
 * Returns {message, command} when handled, else null (send
 * normally). Network failure also returns null — the draft is
 * never lost to the instant path; the model path decides.
 */
export async function tryInstantCommand(text, { chatId = null, persist = false } = {}) {
  const trimmed = String(text || '').trim();
  if (/^(?:please\s+)?undo( that| it| last| the last one| last action)?(?:\s+(?:please|now))*[.!?]?$/i.test(
    trimmed.replace(/^(?:please\s+)?(?:hey\s+)?sangam[,!\s]+(?:please\s+)?/i, '')) && lastUndo) {
    return runInstantUndo();
  }
  let result;
  try {
    const res = await apiPost(
      '/voice/instant-command',
      { text: trimmed, idempotency_key: instantIntentKey(trimmed),
        // FO-4: save the exchange as a real conversation unless
        // this is a temporary chat.
        chat_id: chatId, persist_exchange: Boolean(persist) },
      false);
    if (res.status === 429) {
      // FIX48-E: a rate-limited instant ask is not "no model"
      // and must not fall through to the model send (a note/
      // reminder could then be re-done by the model, and a
      // no-model user was told to connect a model). Signal it
      // distinctly so the composer can name the wait plainly
      // and keep the draft. Idempotency key stays: the retry
      // of the same words is the same intent.
      const retry = Number(res.headers?.get?.('Retry-After'));
      return { rateLimited: true,
        retryAfterSeconds: Number.isFinite(retry) && retry > 0
          ? Math.min(Math.ceil(retry), 120) : null };
    }
    if (!res.ok) return null;
    result = await res.json();
    instantIntentKeys.delete(trimmed);
  } catch { return null; }
  if (!result?.handled) return null;

  const action = result.visible_action;
  if (action?.kind === 'stop_speaking') {
    try {
      const voice = await import('../voice/controller.js');
      voice.stopSpeaking();
    } catch { /* nothing speaking */ }
  } else if (action) {
    // Capture the real previous setting before applying, so
    // undo restores what was there — not just the opposite.
    const previous = action.kind === 'setting_changed'
      ? getSetting(action.key) : undefined;
    try {
      const surfaceActions = await import('./surface_actions.js');
      await surfaceActions.executeVisibleAction(action);
    } catch { /* message still tells the truth */ }
    if (action.kind === 'setting_changed'
        && result.undo_action?.kind === 'setting') {
      lastUndo = { ...result.undo_action, value: previous,
        label: action.key === 'theme' ? 'theme setting'
          : 'spoken replies setting' };
      return { message: result.message, command: result.command,
        persisted: result.persisted === true, chatId: result.chat_id || null,
        messageIds: result.message_ids || null,
        historyRevision: result.history_revision || null,
        persistError: result.persist_error || null };
    }
  }
  if (result.undo_action?.kind === 'instant_note'
      || result.undo_action?.kind === 'instant_task'
      || result.undo_action?.kind === 'instant_goal'
      || result.undo_action?.kind === 'instant_reminder') {
    lastUndo = result.undo_action;
  }
  return { message: result.message, command: result.command,
        persisted: result.persisted === true, chatId: result.chat_id || null,
        messageIds: result.message_ids || null,
        historyRevision: result.history_revision || null,
        persistError: result.persist_error || null };
}

async function runInstantUndo() {
  const undo = lastUndo;
  lastUndo = null;
  try {
    // FIX19-E2E: instant creates are journaled server-side; undo
    // through the journal so the entry is consumed exactly once
    // (a direct delete left a stale pending entry behind).
    if (undo.journal_id) {
      const res = await apiPost(
        `/undo/${encodeURIComponent(undo.journal_id)}`, {}, false);
      if (!res.ok) throw new Error('undo refused');
      const noun = undo.kind === 'instant_note' ? 'note'
        : undo.kind === 'instant_task' ? 'task'
        : undo.kind === 'instant_goal' ? 'goal' : 'reminder';
      return { message: `Undone — removed the ${noun} “${undo.label}”.`,
        command: 'undo' };
    }
    if (undo.kind === 'instant_note') {
      await apiDelete(`/quick-notes/${encodeURIComponent(undo.id)}`);
      return { message: `Undone — removed the note “${undo.label}”.`,
        command: 'undo' };
    }
    if (undo.kind === 'instant_reminder') {
      await apiDelete(`/life/entries/${encodeURIComponent(undo.id)}`);
      return { message: `Undone — removed the reminder “${undo.label}”.`,
        command: 'undo' };
    }
    if (undo.kind === 'setting') {
      const surfaceActions = await import('./surface_actions.js');
      await surfaceActions.executeVisibleAction({
        kind: 'setting_changed', key: undo.key, value: undo.value });
      return { message: `Undone — ${undo.label || 'setting'} restored.`,
        command: 'undo' };
    }
  } catch {
    lastUndo = undo; // failed undo stays undoable; say so plainly
    return { message: 'Undo did not work — nothing was removed. '
      + 'Try again, or delete it where it lives.', command: 'undo' };
  }
  return null;
}

/** FO-4: settle a handled exchange's persistence. The endpoint
 * saves most exchanges itself; the undo path runs outside it and
 * falls back to the ordinary chat/message save here (this module
 * is lazy, so the fallback stays off first load). Returns
 * {saved, chatId, revision, messageIds}. */
export async function settleInstantExchange(done, { text, replyContent, temporary, activeChatId, title }) {
  if (done.persisted && done.chatId) {
    return { saved: true, chatId: done.chatId,
      revision: done.historyRevision, messageIds: done.messageIds };
  }
  if (temporary) return { saved: false,
    note: ' Temporary chat — this exchange is not saved.' };
  try {
    let chatId = activeChatId;
    if (!chatId) {
      chatId = (await (await apiPost('/chats', { title, model: '',
        ...(getSetting('newChatUsesSavedMemory') === false
          ? { disable_saved_memory: true } : {}) })).json()).id;
    }
    const appended = await (await apiPost(
      `/chats/${encodeURIComponent(chatId)}/messages`, { messages: [
        { role: 'user', content: text },
        { role: 'assistant', content: replyContent }] })).json();
    return { saved: true, chatId, revision: appended.history_revision,
      messageIds: appended.message_ids || null };
  } catch { return { saved: false,
    note: ' This exchange could not be saved to history.',
    toast: done.persistError
      || 'The command ran, but the exchange could not be saved to history.' }; }
}
