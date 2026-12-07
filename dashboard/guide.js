const integerFormat = new Intl.NumberFormat("en-US");
export const integer = value => integerFormat.format(value);
export const escape = value => String(value).replace(/[&<>"']/g, character => ({
  "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
})[character]);

export const topics = {
  workload: {
    title: "How busy were the machines?",
    description: "Follow activity over the month and see how much of the requested CPU and memory tasks actually used.",
  },
  association: {
    title: "Which job settings tend to go together?",
    description: "Compare combinations of job settings and see how often they appear alongside a particular ending.",
  },
  classification: {
    title: "Can we predict how a job will end?",
    description: "See what models can learn using the information available when a job first arrives.",
  },
  clustering: {
    title: "Do tasks use resources in similar ways?",
    description: "Group tasks that start out with similar CPU and memory use, then see what those groups look like.",
  },
  reservations: {
    title: "Could Borg reserve less?",
    description: "Replay the historical data to see how much reservation we could release and how often demand would exceed the new requests.",
  },
  methods: { title: "Dataset and methods" },
};

const lessons = {
  workload: [
    ["Why it matters", "When many tasks request more than they tend to use, Borg can appear to have less space for new work. Usage can also spike. Summaries of the gap help us decide which follow-up questions to test."],
    ["What we measured", "We counted recorded events by hour and compared each telemetry task’s request with its average observed use. We also grouped recorded endings by job settings. A job can produce several events."],
  ],
  association: [
    ["Why it matters", "A pattern gives us a group of jobs worth looking at more closely. For example, a combination of request sizes that often appears with cancellation may reveal a common kind of workload."],
    ["How we counted it", "Think of a job as a basket of labels, such as “high CPU request” and “medium memory request.” ECLAT keeps a list of jobs for each label, then finds the jobs shared by those lists. FP-Growth counts the same combinations using a different method."],
  ],
  classification: [
    ["Why it matters", "A prediction at submission time can flag a job for closer monitoring. We need to know which kinds of endings the model catches and how often it sounds a false alarm."],
    ["What the model knew", "It saw six fields, including priority and whether the job had a parent. We trained on earlier jobs, used the next period to choose a model, and measured its performance on a later test period. Outcomes and resource usage arrived after submission."],
  ],
  clustering: [
    ["Why it matters", "Some tasks use a steady amount of CPU or RAM. Others jump around or use a larger share of their request. Groups with similar patterns can help us decide where a single reservation rule might fit well or poorly."],
    ["How we made the groups", "We used each task’s first three complete observations to compute typical use and how much it varied, for both CPU and RAM. K-means finds representative profiles, called centers, and assigns each task to the closest one."],
  ],
  reservations: [
    ["Why it matters", "Reducing a request can leave more room for other tasks. It can also leave this task with too little reserved space. We measured both effects on the same later observations."],
    ["How the replay works", "At each eligible point in the recorded history, the rule looks back at completed usage windows and suggests a new amount. We compare that suggestion with the actual average use in the next window. The historical demand stays fixed in each replay."],
  ],
};

export function lesson(section) {
  return '<div class="lesson-grid">' + lessons[section].map(([title, description]) =>
    '<section class="lesson"><h2>' + title + "</h2><p>" + description + "</p></section>").join("") + "</div>";
}

export function terms(title, entries) {
  return '<details class="reading-guide"><summary>' + title + '</summary><dl>'
    + entries.map(([term, description]) => '<div><dt>' + term + '</dt><dd>' + description + '</dd></div>').join("")
    + '</dl></details>';
}

export function hierarchy() {
  return '<ol class="trace-flow" aria-label="How work is recorded">'
    + '<li><strong>Job</strong><span>A request to do a piece of work</span></li>'
    + '<li><strong>Task</strong><span>One unit of work within a job</span></li>'
    + '<li><strong>Usage window</strong><span>One measurement period for a running task</span></li></ol>';
}

export function figureCards(figures) {
  return '<div class="figure-grid">' + figures.map(figure => {
    const filename = escape(figure.filename);
    return '<figure class="figure-card"><button type="button" class="figure-preview" data-figure="' + filename
      + '" aria-label="Enlarge ' + escape(figure.title) + '"><img loading="lazy" decoding="async" src="./assets/'
      + filename + '" alt=""><span class="figure-zoom" aria-hidden="true">Enlarge</span></button>'
      + '<figcaption><p class="figure-phase">' + escape(figure.phase) + '</p><h3>' + escape(figure.title) + '</h3><p>'
      + escape(figure.caption) + '</p></figcaption></figure>';
  }).join("") + '</div>';
}

export function gallery(data, section) {
  const figures = data.figures.filter(figure => figure.section === section);
  return '<section class="gallery"><div class="section-head"><h2>Figures and evidence</h2></div>'
    + figureCards(figures) + '</section>';
}

export function setupFigureViewer(root, figures) {
  const catalog = new Map(figures.map(figure => [figure.filename, figure]));
  const dialog = document.querySelector("#figure-dialog");
  const image = document.querySelector("#figure-dialog-image");
  const title = document.querySelector("#figure-dialog-title");
  const caption = document.querySelector("#figure-dialog-caption");
  const original = document.querySelector("#figure-dialog-original");
  root.addEventListener("click", event => {
    const button = event.target.closest("[data-figure]");
    const figure = catalog.get(button?.dataset.figure);
    if (!figure) return;
    title.textContent = figure.title;
    image.alt = figure.title;
    image.src = "./assets/" + figure.filename;
    caption.textContent = figure.caption;
    original.href = image.src;
    dialog.showModal();
  });
}
