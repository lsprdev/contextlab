// Abas do site público: Documentação, Tutorial e Experimento, cada uma com endereço próprio.
// Carregado por último, depois dos scripts das abas, que registram o que fazer ao serem exibidas.
(() => {
  const pages = [
    {name: "docs", view: "view-docs", button: "nav-docs", hash: "docs"},
    {name: "tut", view: "view-tut", button: "nav-tut", hash: "tutorial"},
    {name: "exp", view: "view-exp", button: "nav-exp", hash: "experimento"},
  ].filter(p => document.getElementById(p.view) && document.getElementById(p.button));
  const hooks = window.contextlabSiteHooks || {};

  function go(name, push, anchor) {
    const page = pages.find(p => p.name === name) || pages[0];
    for (const p of pages) {
      document.getElementById(p.view).hidden = p !== page;
      const button = document.getElementById(p.button);
      if (p === page) button.setAttribute("aria-current", "page"); else button.removeAttribute("aria-current");
    }
    if (hooks[page.name]) hooks[page.name]();
    if (push) history.replaceState(null, "", page.name === "docs" ? location.pathname + location.search : "#" + page.hash);
    const target = anchor && document.getElementById(anchor);
    if (!target) { window.scrollTo(0, 0); return; }
    // A aba acabou de aparecer e suas animações ajustam a altura à largura visível: rola depois do
    // primeiro desenho e de novo quando o layout assenta.
    requestAnimationFrame(() => target.scrollIntoView());
    setTimeout(() => target.scrollIntoView(), 400);
  }

  for (const p of pages) document.getElementById(p.button).addEventListener("click", () => go(p.name, true));
  // Links internos como <a href="#tutorial/tut-instalar"> ou <a href="#docs/doc-comandos"> trocam de aba sem recarregar.
  document.addEventListener("click", event => {
    const link = event.target.closest("a[href^='#']");
    if (!link) return;
    const [hash, anchor] = decodeURIComponent(link.getAttribute("href").slice(1)).split("/");
    const page = pages.find(p => p.hash === hash);
    if (!page) return;
    event.preventDefault();
    go(page.name, false, anchor);
    history.replaceState(null, "", "#" + hash + (anchor ? "/" + anchor : ""));
  });

  // Endereço aberto direto, editado na barra ou alcançado pelo botão voltar.
  function route(initial) {
    const [hash, anchor] = decodeURIComponent(location.hash.slice(1)).split("/");
    const page = pages.find(p => p.hash === hash);
    // Na abertura, a Documentação já está visível e cuida das próprias âncoras.
    if (page && !(initial && page.name === "docs")) go(page.name, false, anchor);
  }
  window.addEventListener("hashchange", () => route(false));
  route(true);
})();
