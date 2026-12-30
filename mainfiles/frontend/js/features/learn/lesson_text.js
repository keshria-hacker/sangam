function readableLines(markdown) {
  let start = 0;
  let fence = '';
  const lines = [];
  for (const raw of markdown.split('\n')) {
    const text = raw.replace(/\r$/, '');
    const end = start + raw.length + 1;
    const delimiter = /^ {0,3}(\x60{3,}|~{3,})(.*)$/.exec(text);
    if (fence) {
      if (delimiter && delimiter[1][0] === fence[0]
          && delimiter[1].length >= fence.length && !delimiter[2].trim()) fence = '';
    } else if (delimiter && (delimiter[1][0] === '~' || !delimiter[2].includes('\x60'))) {
      fence = delimiter[1];
    } else {
      const heading = /^ {0,3}(#{1,6})[ \t]+(.*)$/.exec(text);
      const title = heading?.[2].replace(/[ \t]+#+[ \t]*$/, '').trim();
      lines.push({ start, end, text, level: heading?.[1].length ?? 0, title });
    }
    start = end;
  }
  return lines;
}

export function lessonDisplay(markdown) {
  let checkLevel = 0;
  let marker;
  let start = 0;
  const content = [];
  const answers = [];
  const keepAnswer = (end) => {
    content.push(markdown.slice(start, marker.start).trimEnd());
    const answer = markdown.slice(marker.end, end).trim();
    if (answer) answers.push(answer);
    start = end;
    marker = undefined;
  };

  for (const line of readableLines(markdown)) {
    const isCheck = (line.level === 2 || line.level === 3)
      && /^check yourself$/i.test(line.title);
    if ((line.level && line.level <= checkLevel) || isCheck) {
      if (marker) keepAnswer(line.start);
      checkLevel = isCheck ? line.level : 0;
    } else if (checkLevel && !marker) {
      const match = /^ {0,3}(?:\*\*)?ANSWER(?:\*\*)?:(?:\*\*)?[ \t]*/i.exec(line.text);
      if (match) marker = { start: line.start, end: line.start + match[0].length };
    }
  }
  if (!marker && start === 0) return { content: markdown, answer: '' };
  if (marker) keepAnswer(markdown.length);
  content.push(markdown.slice(start).trimStart());
  return { content: content.filter(Boolean).join('\n\n'), answer: answers.join('\n\n') };
}

export function splitLessonScenes(markdown) {
  const lines = readableLines(markdown);
  const level = lines.some((line) => line.level === 2) ? 2 : 3;
  const headings = lines.filter((line) => line.level === level && line.title);
  if (headings.length) {
    const scenes = [];
    const introduction = markdown.slice(0, headings[0].start).trim();
    if (introduction) scenes.push({ title: 'Introduction', markdown: introduction });
    headings.forEach((heading, index) => {
      const end = headings[index + 1]?.start ?? markdown.length;
      scenes.push({ title: heading.title, markdown: markdown.slice(heading.start, end).trim() });
    });
    return scenes;
  }

  const paragraphs = [];
  let start = 0;
  for (const line of lines) {
    if (line.text.trim()) continue;
    const paragraph = markdown.slice(start, line.start).trim();
    if (paragraph) paragraphs.push(paragraph);
    start = line.end;
  }
  const tail = markdown.slice(start).trim();
  if (tail) paragraphs.push(tail);

  const perScene = Math.max(1, Math.ceil(paragraphs.length / 4));
  const scenes = [];
  for (let start = 0; start < paragraphs.length; start += perScene) {
    scenes.push({
      title: `Part ${scenes.length + 1}`,
      markdown: paragraphs.slice(start, start + perScene).join('\n\n'),
    });
  }
  return scenes;
}
