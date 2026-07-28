const quill = new Quill('#editor', { theme: 'snow' });

document.getElementById('compose-form').addEventListener('submit', () => {
  document.getElementById('body_html').value = quill.root.innerHTML;
  document.getElementById('body_text').value = quill.getText();
});
