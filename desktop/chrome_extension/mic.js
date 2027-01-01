// Один раз запросить доступ к микрофону для расширения (в боковой панели Chrome сам запрос не показывает).
document.getElementById('go').onclick = async () => {
  const s = document.getElementById('s');
  try {
    const st = await navigator.mediaDevices.getUserMedia({audio: true});
    st.getTracks().forEach(t => t.stop());
    s.textContent = 'Готово. Эту вкладку можно закрыть и нажать 🎤 в панели Джарвиса.';
  } catch (e) {
    s.textContent = 'Доступ не дан. Нажмите на значок замка или камеры в адресной строке и разрешите микрофон.';
  }
};
