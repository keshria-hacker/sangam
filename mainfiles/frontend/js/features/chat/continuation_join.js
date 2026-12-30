/**
 * Continue-join for a resumed reply (FIX42-B): the screen must glue
 * prefix + continuation exactly as the server saves it, so a
 * reopened code fence / repeated tail never shows broken text and
 * prose cut mid-word never gains a blank line. Display must equal
 * saved text; this mirrors backend/continuation.py
 * join_continuation case for case.
 *
 * P51B118-A: split out of chat.js and dynamic-imported only when a
 * Continue/resume generation starts, so first load no longer ships
 * it to every session that never continues a reply. chat.js awaits
 * it before streaming begins, so the paint/message-end/final joins
 * stay synchronous and identical.
 */
export function joinContinuation(prefix, continuation) { // P51B9-A P51B11-A
  if (!prefix) return continuation;
  if (!continuation) return prefix;
  let fragment = /(?:[A-Za-z]{3,}|[\u0900-\u097f]{2,}|(?<=\s)[\u0900-\u097f])$/.exec(prefix);
  if (!fragment) {
    const stem = /[A-Za-z]{2}$/.exec(prefix);
    if (stem && (new RegExp(`^${stem[0]}['’][A-Za-z]`, 'i')
        .test(continuation)
      || /(?:\*\*|__|[*_`])$/.test(prefix.slice(0, stem.index)))) {
      fragment = stem;
    }
  }
  const firstWord = /^(?:[A-Za-z]+(?:['’][A-Za-z]+)?|[\u0900-\u097f]+)/
    .exec(continuation);
  const beforeFragment = fragment && fragment.index > 0
    ? prefix[fragment.index - 1] : '';
  const identifierTail = /[A-Za-z0-9]/.test(beforeFragment)
    || (beforeFragment === '_'
      && prefix[fragment.index - 2] !== '_');
  if (fragment && firstWord
      && firstWord[0].length > fragment[0].length
      && firstWord[0].toLowerCase()
        .startsWith(fragment[0].toLowerCase())
      && !identifierTail) {
    return prefix.slice(0, fragment.index) + continuation;
  }
  // P51B7-B
  const decimal = /(?<![\d.])(\d+(?:\.\d+)+)$/.exec(prefix);
  const dnum = /^\d+(?:\.\d+)+/.exec(continuation);
  if (decimal && dnum && dnum[0].length > decimal[1].length
      && dnum[0].startsWith(decimal[1])) {
    return prefix.slice(0, decimal.index) + continuation;
  }
  // P51B6-A
  const digits = /(?<![\d.,])(\d{2,})$/.exec(prefix);
  const num = /^\d+/.exec(continuation);
  if (digits && num && num[0].length > digits[1].length
      && num[0].startsWith(digits[1])) {
    return prefix.slice(0, digits.index) + continuation;
  }
  const fenceLine = /^\s*(`{3,}|~{3,})\s*(.*?)\s*$/; // P51B76-G
  let openLang = null;
  let openFence = '';
  let openAt = -1;
  let pos = 0;
  for (const line of prefix.split('\n')) {
    const match = fenceLine.exec(line);
    if (match && !match[2].includes(match[1][0])) {
      // FIX43-B/FIX44-B
      if (openLang === null) {
        openLang = match[2] || '';
        openFence = match[1];
        openAt = pos + line.length + 1;
      } else if (match[1][0] === openFence[0]
          && match[1].length >= openFence.length && !match[2]) {
        openLang = null;
        openFence = '';
        openAt = -1;
      }
    }
    pos += line.length + 1;
  }
  // Defect B mirror: preamble + reopened fence + restarted file
  // drop to the missing remainder in the same block.
  // Refine A mirror: greeting/apology preamble, colon-less
  // preamble before a fence, bare reopened fence, CRLF and
  // whitespace-drifted restart (see backend continuation.py).
  const preambleRe = /^\s*(?:(?:sure|of course|certainly|great|okay|ok|absolutely|no problem)[!,.—–-]?\s+)?(?:sorry[^\n,]{0,40},\s*)?(?:\.\.\.|…)?\s*(?:here(?:'s| is)|continuing|continued|the (?:completed|complete|full|rest(?: of)?)|complete(?:d)? (?:code|reply|file)|full code|remaining (?:code|part))\b[^\n]{0,100}[:.]\s*\n/i;
  // PPT lane B mirror: multi-line preamble before a reopened
  // fence, and a preamble hidden behind a bare fence, drop to
  // the missing remainder (see backend continuation.py).
  const proseLine = (line) => line.length > 0 && line.length <= 120
    && !/[{}();=<>]/.test(line)
    && (/[:.!।]$/.test(line.trimEnd())
      || /\b(?:here|continu\w*|rest|complete\w*|full|remaining|code|reply|file)\b/i
        .test(line));
  // Round L-A mirror: only a fence that could reopen the open
  // block is a reopen; a shorter/other fence is inner content.
  const canReopen = (fence) => !openFence
    || (fence[0] === openFence[0] && fence.length >= openFence.length);
  const stripReopen = (value) => {
    let text = value;
    for (let pass = 0; pass < 3; pass += 1) {
      const before = text;
      text = text.replace(/^\n+/, '');
      text = text.replace(preambleRe, '').replace(/^\n+/, '');
      const lines = text.split('\n');
      for (let at = 1; at < Math.min(5, lines.length); at += 1) {
        const fence = fenceLine.exec(lines[at]);
        if (fence && fence[2] && canReopen(fence[1])
            && !fence[2].includes(fence[1][0])
            && lines.slice(0, at).every(
              (line) => proseLine(line) || !line.trim())
            && lines.slice(0, at).some((line) => line.trim())) {
          text = lines.slice(at).join('\n');
          break;
        }
        if (lines[at].trim() && !proseLine(lines[at])) break;
      }
      const [first, ...rest] = text.split('\n');
      const match = fenceLine.exec(first);
      if (match && canReopen(match[1])
          && !match[2].includes(match[1][0])) {
        if (match[2]) text = rest.join('\n');
        else if (rest.length && new RegExp(
          `^[ \\t]*\\${match[1][0]}{3,}[ \\t]*$`, 'm')
          .test(rest.join('\n'))) text = rest.join('\n');
      }
      if (text === before) break;
    }
    return text;
  };
  const restartTail = (code, text) => {
    if (!code.trim() || !text.trim()) return null;
    if (text.startsWith(code)) return text.slice(code.length);
    if (code.startsWith(text)) return '';
    const codeLines = code.split('\n');
    const textLines = text.split('\n');
    const n = codeLines.length;
    const sameHead = (count) => Array.from({ length: count },
      (_, i) => codeLines[i].trim() === textLines[i].trim())
      .every(Boolean);
    if (n >= 2 && textLines.length >= n && sameHead(n - 1)) {
      const last = codeLines.at(-1).trim();
      const restarted = textLines[n - 1].trimStart();
      if (!last) return textLines.slice(n - 1).join('\n');
      if (restarted.startsWith(last)) {
        const rest = restarted.slice(last.length);
        return rest || textLines.length > n
          ? [rest, ...textLines.slice(n)].join('\n') : '';
      }
    }
    const m = textLines.length;
    if (m >= 1 && m <= n && textLines.at(-1).trim()
        && sameHead(m - 1)
        && codeLines[m - 1].trim()
          .startsWith(textLines.at(-1).trim())) return '';
    return null;
  };
  const mergeSplit = (text) => text.replace(
    /\n(`{3,}|~{3,})[ \t]*\n[ \t]*\n?[ \t]*\1[^\n]*\n/g, '\n')
    // PPT lane B mirror: close + lead-in prose + reopen is one
    // block, not two (backend _merge_split_fences).
    .replace(/\n(`{3,}|~{3,})[ \t]*\n((?:[^\n]{1,120}\n){1,2}?)[ \t]*\1[^\n]*\n/g,
      (whole, _fence, between) => {
        const lines = between.split('\n').filter((line) => line.trim());
        return lines.length && lines.every(proseLine) ? '\n' : whole;
      });
  const dropRepeatedTail = (text) => { if (/^\[\^[^\]]+\]:/.test(text)) return text; // P51B14-A footnote def
    if (prefix.endsWith('\n')) {
      const prefixLines = prefix.replace(/\n+$/, '').split('\n');
      const contLines = text.split('\n');
      const last = prefixLines.at(-1);
      const [first, ...rest] = contLines;
      // FIX44-B
      if (rest.length && last.trim()
          && first.trimEnd() === last.trimEnd()) {
        return rest.join('\n');
      }
      for (let size = Math.min(prefixLines.length,
          contLines.length - 1); size > 0; size -= 1) {
        if (prefixLines.slice(-size).map((l) => l.trimEnd()).join('\n')
            === contLines.slice(0, size).map((l) => l.trimEnd()).join('\n')
            && contLines.slice(0, size).some((l) => l.trim())) {
          return contLines.slice(size).join('\n');
        }
      }
    }
    if (!prefix.endsWith('\n')) {
      // Round L-A mirror: exact whole last line re-emitted
      // first ("x += 1" twice, "}}" glue) is a restart.
      const last = prefix.split('\n').at(-1);
      const [first, ...rest] = text.split('\n');
      if (last.trim() && first.trimEnd() === last.trimEnd()
          && !fenceLine.test(last)
          && (/[\p{L}\p{N}]/u.test(last)
            || ['}', ')', ']', ';'].includes(last.trim()))) {
        return rest.length ? `\n${rest.join('\n')}` : '';
      }
    }
    const limit = Math.min(prefix.length, text.length, 2000);
    for (let size = limit; size > 11; size -= 1) {
      const overlap = text.slice(0, size);
      if (prefix.endsWith(overlap)
          && (overlap.includes('\n') || size >= 24)) {
        return text.slice(size);
      }
    }
    // FIX47-B
    if (prefix.endsWith('...') && text.startsWith('...')) {
      return text.slice(3);
    }
    if (prefix.endsWith('…') && text.startsWith('…')) {
      return text.slice(1);
    }
    if (prefix.endsWith('-') && !prefix.endsWith('--')
        && /^-[A-Za-z]/.test(text)) {
      return text.slice(1);
    }
    const punct = /^\s*([,;:])(\s)/.exec(text);
    if (punct && prefix.endsWith(punct[1])) {
      return punct[2] + text.slice(punct[0].length);
    }
    // FIX48-B
    if (prefix && '?!.;:—–'.includes(prefix.at(-1))
        && text.startsWith(prefix.at(-1))
        && text[1] && /[\sA-Za-z0-9]/.test(text[1])) {
      return text.slice(1);
    }
    const spacePunct = /^\s+([,.;:!?])(\s|$)/.exec(text);
    if (spacePunct && prefix
        && /[A-Za-z0-9"']/.test(prefix.at(-1))) {
      return spacePunct[1]
        + text.slice(spacePunct[0].length - spacePunct[2].length);
    }
    const single = /(?:^|\s)([A-Za-z])$/.exec(prefix);
    if (single && new RegExp(`^${single[1]}\\s`).test(text)) {
      return ` ${text.slice(2)}`;
    }
    // FIX49-B
    const digit = /(?:^|\s)(\d)$/.exec(prefix);
    if (digit && new RegExp(`^${digit[1]}\\s`).test(text)) {
      return ` ${text.slice(2)}`;
    }
    // FIX50-B
    const seq = /(?:^|[\s,])(\d{1,9}|[A-Za-z])\s*(?:,\s*|\s+)(\d{1,9}|[A-Za-z])$/.exec(prefix);
    if (seq && new RegExp(`^${seq[2]}(?:\\s|,)`).test(text)) {
      return text.slice(seq[2].length);
    }
    if (prefix.trimEnd().endsWith('...')
        && text.startsWith('...')) {
      return text.slice(3);
    }
    if (prefix.endsWith('..') && !prefix.endsWith('...')
        && text.startsWith('..') && !text.startsWith('...')) {
      return text.slice(2);
    }
    if (prefix.endsWith('--') && text.startsWith('--')) {
      return text.slice(2);
    }
    // FIX45-B/FIX47-B
    for (let size = Math.min(limit, 120); size > 1; size -= 1) {
      const overlap = text.slice(0, size);
      if (size === 3 && !/[ ']/.test(overlap)) continue;
      if (size === 2 && !(overlap.includes("'")
          && /[ .,!]/.test(text[2] || ''))) continue;
      if (prefix.endsWith(overlap)
          && /[^A-Za-z0-9]/.test(overlap) && overlap.trim()) {
        return text.slice(size);
      }
    }
    // FIX46-B
    for (let size = Math.min(limit, 60); size > 2; size -= 1) {
      const overlap = text.slice(0, size);
      if (!/^[A-Za-z]+$/.test(overlap)
          || !prefix.endsWith(overlap)) continue;
      const before = prefix.slice(0, prefix.length - size);
      if (before && /[A-Za-z0-9_]$/.test(before)) continue;
      if (/[A-Za-z]/.test(text[size] || '')) {
        return text.slice(size);
      }
    }
    return text;
  };
  if (openLang !== null) {
    let text = stripReopen(
      continuation.replace(/\r\n/g, '\n').replace(/\r/g, '\n'));
    const tail = restartTail(
      openAt >= 0 ? prefix.slice(openAt) : '', text);
    if (tail !== null) {
      text = tail;
      if (!text) return prefix;
    }
    text = mergeSplit(dropRepeatedTail(text));
    if (fenceLine.test(text.trim()) && !prefix.endsWith('\n')) return `${prefix}\n${text.trim()}`;
    // Round L-A mirror: a starting fence line is its own line.
    const firstFence = fenceLine.exec(text.split('\n')[0]);
    if (firstFence && !firstFence[2].includes(firstFence[1][0])
        && !prefix.endsWith('\n')) return `${prefix}\n${text}`;
    if (/^\s{2,}\S/.test(text) && !prefix.endsWith('\n')) return `${prefix}\n${text}`;
    const opener = /(?:^|\n)([ \t]*)(?:def|class|if|elif|else|for|while|try|except|finally|with)\b[^\n]*:\s*$/.exec(prefix); if (opener && /^(?!(?:else|elif|except|finally)\b)[A-Za-z_#'"]/.test(text)) return `${prefix.trimEnd()}\n${opener[1]}    ${text}`; // P51B18-A colon block
    if (text && !/[\n \t]$/.test(prefix) && ((/[)\]};]$/.test(prefix) && /^[A-Za-z_#]/.test(text)) || (/\d$/.test(prefix) && /^(?:[A-Za-z_]\w*\s*=(?!=)|return\b|if\b|for\b|while\b|def\b|class\b|import\b|from\b|print\b)/.test(text)) || (/[A-Za-z0-9_'\"]$/.test(prefix) && /^(?:import|from|let|var|const)\s+\w/.test(text)) || /(?:^|\n)\s*(?:return\b.*|pass|break|continue)$/.test(prefix) && /^(?:[A-Za-z_]\w*\s*=(?!=)|return\b|if\b|for\b|while\b|def\b|class\b|import\b|from\b|print\b|let\b|var\b|const\b)/.test(text))) return `${prefix}\n${text}`; // P51B16-A complete statement, P51B17-A
    return prefix + text;
  }
  // Defect B mirror: cut after a closing fence + reopened block
  // merges into the one block (see backend join_continuation).
  const closed = /\n[ \t]*(`{3,}|~{3,})[ \t]*\n?$/.exec(prefix);
  continuation = continuation.replace(/\r\n/g, '\n').replace(/\r/g, '\n');
  let reopened = continuation.replace(/^\n+/, '')
    .replace(preambleRe, '').replace(/^\n+/, '');
  const fence = fenceLine.exec(reopened.split('\n')[0]);
  if (closed && fence && fence[2]
      && !fence[2].includes(fence[1][0])) {
    const stripped = stripReopen(continuation);
    const body = prefix.slice(0, closed.index + 1);
    const openers = [...body.matchAll(/^[ \t]*(`{3,}|~{3,})[^\n]*\n/gm)];
    const code = openers.length
      ? body.slice(openers.at(-1).index + openers.at(-1)[0].length) : '';
    const tail = restartTail(code, stripped);
    if (tail === '') return prefix;
    prefix = body; // dropRepeatedTail reads the prefix
    const merged = mergeSplit(dropRepeatedTail(
      tail !== null ? tail : stripped));
    return (body.endsWith('\n') ? body : `${body}\n`)
      + merged.replace(/^\n+/, '');
  }
  const text = dropRepeatedTail(continuation);
  if (!text) return prefix;
  if (prefix.endsWith('\n') || text.startsWith('\n')) {
    if (/[.!?।]$/.test(prefix.trimEnd())) {
      return `${prefix.replace(/\n+$/, '')}\n\n${text.replace(/^\n+/, '')}`;
    }
    return prefix.endsWith('\n')
      ? prefix + text.replace(/^\n+/, '') : prefix + text;
  }
  const tail = prefix.trimEnd();
  const head = text.trimStart();
  // P51B8-A
  const token = tail.split(/\s+/).at(-1) || tail;
  if (/^(?:[A-Z]\.){2,}$/.test(token) && /^[A-Z]\./.test(head)) {
    return `${tail}${head}`;
  }
  if (/^[\p{Lu}\d]/u.test(head) && (/^(?:[A-Z]\.)+$/.test(token)
      || /^(?:Dr|Mr|Mrs|Ms|Prof|St|Sr|Jr|vs|approx|fig|no|etc|Rs|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)\.$/i.test(token))) {
    return `${tail} ${head}`;
  }
  if (tail.endsWith('.') && /^[\p{L}\p{N}]/u.test(head)
      && (token.includes('://') || token.includes('@')
        || /^www\./i.test(token))) return `${tail}${head}`;
  if (/^\d+\.$/.test(tail) && /^\d/.test(head)) return `${tail}${head}`;
  if (/(?:^|\n)\d{1,3}[.)]$/.test(tail) && /^[\p{L}\p{N}]/u.test(head)) return `${tail} ${head}`;
  if (tail.endsWith(' /') && /^\w/.test(head)) return `${tail} ${head}`;
  // P51B119-A: item shape mirrors backend _item exactly — the
  // old \w+[.)] also caught Q1./Q2. question sections here,
  // giving one newline on screen where the saved paragraph
  // break (label rule below) has two.
  if (/^(?:[-*+•]|\d+[.)]|(?:i{1,3}|iv|v|vi{0,3}|ix|x)[.)]|[A-Za-z][.)]|[\u0900-\u097f][.)]|\([A-Za-z0-9]+\))\s/i.test(head) && /(?:^|\n)\s*(?:[-*+•]|\d+[.)]|(?:i{1,3}|iv|v|vi{0,3}|ix|x)[.)]|[A-Za-z][.)]|[\u0900-\u097f][.)]|\([A-Za-z0-9]+\))\s/i.test(tail)) return `${tail}\n${text.replace(/^\n/, '')}`; // P51B14-A
  // P51B15-A mirror: labelled sections. P51B119-A: mirror the
  // backend P51B25-A guard too — after a sentence terminator the
  // paragraph break below owns the join ("First part." +
  // "Second part." is \n\n saved, was \n on screen).
  if (!/^\s/.test(text) && !/[.!?।]$/.test(tail)) { let c, d; const L='(?:Step|Part|Chapter|Question|Example|Case|Method|Day|Level|Rule|Note|Figure|Table|Unit|Lesson|Section|Topic|Week|Option|Phase|Round|Match|Game|Set|Act|Scene|Verse|Line|Point|Tip|Stanza|Couplet|Hymn|Psalm|Module|Lecture|Session|चरण|प्रश्न|भाग|अध्याय|उदाहरण)'; const N='(?:\\d+|[A-Za-z]|one|two|three|four|five|six|seven|eight|nine|ten)'; const S='(Note|Warning|Tip|Example|Caution|Important|Summary|Conclusion|Introduction|Problem|Solution|Cause|Effect|Before|After|Input|Output|Question|Answer|Pros|Cons|Advantages|Disadvantages|सारांश|निष्कर्ष|प्रश्न|उत्तर|लाभ|हानि|Advantage|Disadvantage|Definition|Formula|Given|Find|Theorem|Proof|Statement|Reason|Claim|Evidence|Hypothesis|Observation|Inference|Do|Don\'t|Avoid|True|False|Morning|Evening|फायदा|नुकसान|कारण|परिणाम|उदाहरण|व्याख्या|Result|Benefits|Drawbacks|Old|New|To find|Known|Unknown|Start|End|Trick|Myth|Fact|Right|Wrong|Correct|Incorrect|Yes|No|For|Against|Day|Night|Summer|Winter|Theory|Practice|Explanation|Hindi|English|Singular|Plural|Present|Past|Active|Passive|Direct|Indirect|समस्या|समाधान|सही|गलत|सत्य|असत्य|दिन|रात|Good|Bad|Hot|Cold|Fast|Slow|High|Low|Big|Small|Easy|Hard|Simple|Complex|Safe|Unsafe|Legal|Illegal|Public|Private|Local|Global|Online|Offline|Digital|Analog|Manual|Automatic|Free|Paid|Open|Closed|Full|Empty|First|Last|Top|Bottom|Left|Right|North|South|East|West|Urban|Rural|Modern|Traditional|Natural|Artificial|Positive|Negative|Strength|Weakness|Strengths|Weaknesses|Opportunity|Threat|Opportunities|Threats|Demand|Supply|Income|Expense|Revenue|Cost|Profit|Loss|Assets|Liabilities|Debit|Credit|Import|Export|Buyer|Seller|Teacher|Student|Doctor|Patient|Father|Mother|Brother|Sister|Husband|Wife|King|Queen|अच्छा|बुरा|गर्म|ठंडा|तेज़|धीमा)'; const a=new RegExp(`(?:^|\\n)\\s*(?:\\*\\*)?(${L})\\s+${N}(?:\\s*[:.)]|\\s+[-–—])`,'i').exec(tail); const b=new RegExp(`^(?:\\*\\*)?(${L})\\s+${N}(?:\\s*[:.)]|\\s+[-–—])`,'i').exec(head); if ((a&&b&&a[1].toLowerCase()===b[1].toLowerCase())||(/(?:^|\n)\s*Q\.?\d+[.)]\s/i.test(tail)&&/^Q\.?\d+[.)]\s/i.test(head))||(/(?:^|\n)\s*\*\*[^*\n]{1,40}:\*\*/.test(tail)&&/^\*\*[^*\n]{1,40}:\*\*/.test(head))||(/(?:^|\n)\s*(?:Pros|Advantages):/.test(tail)&&/^(?:Cons|Disadvantages):/.test(head))||(/(?:^|\n)\s*(?:Q|Question):/.test(tail)&&/^(?:A|Answer):/.test(head))||(/(?:^|\n)\s*Note:/.test(tail)&&/^Warning:/.test(head))||(/(?:^|\n)\s*Ans:/.test(tail)&&/^Ans:/.test(head))||(/(?:^|\n)\s*\d{1,3}:\s/.test(tail)&&/^\d{1,3}:\s/.test(head))||(/(?:^|\n)\s*(?:First|Firstly)[,:]?\s/.test(tail)&&/^(?:Second|Secondly)[,:]?\s/.test(head))||((c=new RegExp(`(?:^|\\n)\\s*${S}:`).exec(tail))&&(d=new RegExp(`^${S}:`).exec(head)))||(/(?:^|\n)\s*(?:Laabh|लाभ):/.test(tail)&&/^(?:Haani|हानि):/.test(head))||(/(?:^|\n)\s*Finally[,:]?\s/.test(tail)&&/^In conclusion[,:]?\s/.test(head))||(/(?:^|\n)\s*(?:पहला|पहली|Pehla)[\s:]/.test(tail)&&/^(?:दूसरा|दूसरी|Doosra|Dusra)[\s:]/.test(head))) return `${tail}\n${head}`; } // P51B17-A labels P51B18-A P51B19-A P51B20-A P51B21-A P51B22-A
  if (/^\s{2,}\S/.test(text) && (tail.endsWith(':') || /^(?:return|pass|print)\b/.test(head))) return `${tail}\n${text}`;
  if (tail.endsWith(':') && /^(?:mailto|tel):$/i.test(token)) return `${tail}${head}`;
  if (/^[A-Za-z0-9_-]+\.$/.test(token) && /^(?:txt|pdf|py|js|html|css|json|csv|md|docx|xlsx|png|jpg|jpeg|zip)(?:\s|$|[.,;:!?])/i.test(head)) return `${tail}${head}`;
  if (!/^\s/.test(text) && /^[\p{L}\p{N}]/u.test(head)
      && (/%$|[)\]}”’]$/.test(tail) || /\s(?:==|!=|<=|>=|\+=|-=|\*=|\/=|\*\*|\/\/|&&|\|\||<<|>>|[=+<>&|^])$/.test(tail)
        || (/\d$/.test(tail) && /^[A-Za-z]+/.test(head)
          && (head.match(/^[A-Za-z]+/)[0].length >= 3
            || token.includes('.'))))) return `${tail} ${head}`;
  if (/ [—–]$/.test(tail) && /^[\p{L}\p{N}]/u.test(head) && !/^\s/.test(text)) return `${tail} ${head}`;
  if (/(?:^|\n)\s*(?:[-*+]|\d+[.)])\s+\S/.test(tail) && /^(?:[-*+]\s|\d+[.)]\s)/.test(head) && !/^\s/.test(text)) return `${tail}\n${head}`;
  if (/(?:^|\n)\s*[-*+]$/.test(tail) && /^[\p{L}\p{N}]/u.test(head) && !/^\s/.test(text)) return `${tail} ${head}`;
  if (/\.(?:txt|pdf|py|js|html|css|json|csv|md|docx|xlsx|png|jpg|jpeg|zip)$/i.test(token) && /^[A-Za-z]{3,}/.test(head) && !/^\s/.test(text)) return `${tail} ${head}`;
  if (tail.endsWith(',') && tail.split('\n').at(-1).includes(', ') && /^\d/.test(head) && !/^\s/.test(text)) return `${tail} ${head}`;
  const lastLine = tail.split('\n').at(-1).trim();
  if (lastLine.startsWith('|') && lastLine.endsWith('|') && head.startsWith('|') && !/^\s/.test(text)) return `${tail}\n${head}`;
  if (lastLine.startsWith('>') && head.startsWith('>') && !/^\s/.test(text)) return `${tail}\n${head}`;
  if (/^#{1,6}\s+\S/.test(lastLine) && (/^[\p{Lu}\d]/u.test(head) || /^(?:[-*+]\s|\d+[.)]\s|#{1,6}\s|>)/.test(head)) && !/^\s/.test(text)) return `${tail}\n\n${head}`;
  if (/^(?:-{3,}|\*{3,}|_{3,})$/.test(lastLine) && /^[\p{L}\p{N}#]/u.test(head) && !/^\s/.test(text)) return `${tail}\n\n${head}`;
  if (/^={3,}$/.test(lastLine) && /^[\p{L}\p{N}]/u.test(head) && !/^\s/.test(text)) return `${tail}\n\n${head}`; // P51B14-A setext
  if (/^\[\^[^\]]+\]:/.test(head) && !/^\s/.test(text)) return `${tail}\n\n${head}`;
  if (/^[\p{L}]/u.test(head) && !/^\s/.test(text) && (/°[CF]?$/.test(tail) || /[\u2080-\u2089][A-Za-z]$/.test(tail))) return `${tail} ${head}`;
  if ((/^[\p{L}\p{N}]/u.test(head) || head.startsWith('**')) && !/^\s/.test(text) && (/\*\*[^*]+\*\*$/.test(tail) || /(?<!\*)\*[^*]+\*$/.test(tail) || /`[^`]+`$/.test(tail) || /(?:~~[^~]+~~|\$\$?[^$]+\$\$?|"[^"]+"|'[^']+')$/.test(tail) || /\p{Extended_Pictographic}$/u.test(tail))) return `${tail} ${head}`;
  if (tail.endsWith(':')
      && /^(?:[-*+]\s|\d+[.)]\s|#{1,6}\s)/.test(head)) {
    return `${tail}\n${head}`;
  }
  const digitCut = tail.length >= 2 && /\d/.test(tail.at(-2))
    && /\d/.test(head[0] || '');
  // FIX43-B/FIX44-B mirror: terminator spacing.
  if (/[.!?।:;,]$/.test(tail) && head && /[\p{L}\p{N}]/u.test(head[0])
      && !/^\s/.test(text) && !digitCut) {
    if (/[.!?।]$/.test(tail)
        && (/\p{Lu}/u.test(head[0])
          || '#>-*0123456789'.includes(head[0]))) {
      return `${tail}\n\n${head}`;
    }
    return `${tail} ${head}`;
  }
  if (/[.!?।:;]$/.test(tail) && head
      && (/\p{Lu}/u.test(head[0]) || '#>-*0123456789'.includes(head[0]))
      && !digitCut) {
    if (/[.!?।]$/.test(tail)) return `${tail}\n\n${head}`;
    return /^\s/.test(text) ? prefix + text : `${tail} ${head}`;
  }
  // P51B6-A mirror: spacing.
  if (prefix.endsWith(' ') && text.startsWith(' ')) {
    return prefix + text.replace(/^ +/, '');
  }
  if (tail.endsWith('…') && /^[A-Za-z\u0900-\u097f]/.test(head)
      && !/^\s/.test(text)) {
    return `${tail} ${head}`;
  }
  return prefix + text;
}
