// /avatars/: one card at a time. Without this every card is on the page,
// one after another, and the picker is a list of links down to them; with it
// the picker shows the card it names in the same place, and the address
// keeps which one (#cass), so a link to an avatar opens on it.
const hall = document.querySelector("[data-avatar-hall]");

if (hall) {
  const cards = new Map(Array.from(hall.querySelectorAll("[data-avatar]"), (card) => [card.dataset.avatar, card]));
  const picks = Array.from(document.querySelectorAll("[data-avatar-pick]"));
  const first = cards.keys().next().value;

  const show = (slug) => {
    if (!cards.has(slug)) slug = first;
    cards.forEach((card, key) => (card.hidden = key !== slug));
    picks.forEach((pick) => {
      if (pick.closest(".avatar-picker")) pick.setAttribute("aria-current", String(pick.dataset.avatarPick === slug));
    });
    return cards.get(slug);
  };

  picks.forEach((pick) => {
    pick.addEventListener("click", (event) => {
      event.preventDefault();
      const slug = pick.dataset.avatarPick;
      const card = show(slug);
      history.replaceState(null, "", `#${slug}`);
      // From the feature table the card is a long way up; from the picker it
      // is right below, and the page should not jump.
      if (!pick.closest(".avatar-picker")) hall.scrollIntoView({ block: "start" });
      else if (card.getBoundingClientRect().top > innerHeight) card.scrollIntoView({ block: "nearest" });
    });
  });

  const fromHash = () => {
    const slug = decodeURIComponent(location.hash.slice(1));
    if (cards.has(slug)) {
      show(slug);
      hall.scrollIntoView({ block: "start" });
    } else {
      show(first);
    }
  };

  addEventListener("hashchange", fromHash);
  fromHash();
}
