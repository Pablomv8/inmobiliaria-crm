(() => {
  const form = document.getElementById('web-publication-form');
  const preview = document.querySelector('[data-publication-preview]');
  if (!form || !preview) return;

  const title = preview.querySelector('[data-preview-title]');
  const location = preview.querySelector('[data-preview-location]');
  const price = preview.querySelector('[data-preview-price]');
  const image = preview.querySelector('[data-preview-cover]');
  const placeholder = preview.querySelector('[data-preview-placeholder]');
  const cover = form.elements.namedItem('cover');
  const savedCover = image.getAttribute('src');
  const currency = new Intl.NumberFormat('es-ES', { style: 'currency', currency: 'EUR', minimumFractionDigits: 0 });
  let temporaryCover;

  function updateText() {
    const value = (name) => form.elements.namedItem(name).value.trim();
    title.textContent = value('title') || 'Título del anuncio';
    location.textContent = [value('city'), value('area_name')].filter(Boolean).join(' · ') || 'Localidad';
    const amount = Number(value('price'));
    const period = preview.dataset.operation === 'rent' ? ' / mes' : '';
    price.textContent = Number.isFinite(amount) && amount > 0 ? currency.format(amount) + period : 'Precio a indicar';
  }

  function showCover(source) {
    if (source) image.src = source;
    else image.removeAttribute('src');
    image.hidden = !source;
    placeholder.hidden = Boolean(source);
  }

  form.addEventListener('input', updateText);
  cover.addEventListener('change', () => {
    if (temporaryCover) URL.revokeObjectURL(temporaryCover);
    const file = cover.files[0];
    temporaryCover = file && ['image/jpeg', 'image/png', 'image/webp'].includes(file.type)
      ? URL.createObjectURL(file) : null;
    showCover(temporaryCover || savedCover);
  });
  updateText();
})();
