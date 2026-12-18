// Chrome은 이 함수를 페이지와 분리된 실행 환경에 복사한다.
export function readVisibleVideo(expectedId = null, seconds = null) {
  const url = new URL(location.href);
  const id = url.searchParams.get('v');
  if (!['www.youtube.com','youtube.com','m.youtube.com'].includes(url.hostname) ||
      url.protocol !== 'https:' || url.pathname !== '/watch' || !/^[\w-]{11}$/.test(id || ''))
    return {error: 'YouTube 일반 영상 페이지에서 실행해 주세요.'};
  const player = document.querySelector('video.html5-main-video, video');
  if (expectedId !== null) {
    if (id !== expectedId) return {error:'영상이 바뀌었습니다. 다시 분석해 주세요.'};
    if (!player || !Number.isFinite(player.duration) || seconds < 0 || seconds >= player.duration)
      return {error:'이 영상에서 이동할 수 없는 시간입니다.'};
    player.currentTime = seconds;
    return {id};
  }
  const watch=document.querySelector('ytd-watch-flexy[video-id]');
  if (watch && watch.getAttribute('video-id') !== id)
    return {error:'다음 영상으로 전환 중입니다. 잠시 후 다시 분석하세요.'};
  const comments = [];
  const seen = new Set();
  for (const node of document.querySelectorAll('ytd-comment-thread-renderer #content-text, ytm-comment-thread-renderer .comment-text')) {
    if (node.closest('ytd-comment-replies-renderer,[hidden]') || !node.checkVisibility()) continue;
    const content = node.innerText.replace(/\s+/g,' ').trim().slice(0,700);
    if (!content || seen.has(content)) continue;
    seen.add(content);
    comments.push(content);
    if (comments.length === 500) break;
  }
  return {id,comments,duration: Number.isFinite(player?.duration) ? Math.floor(player.duration) : null};
}

export async function activeVideo(expectedId=null, seconds=null) {
  try {
    const [tab] = await chrome.tabs.query({active:true,currentWindow:true});
    const [{result}] = await chrome.scripting.executeScript({
      target:{tabId:tab.id},func:readVisibleVideo,args:[expectedId,seconds]
    });
    return result;
  } catch {
    throw new Error('영상 탭에서 확장 아이콘을 다시 눌러 접근을 허용하세요.');
  }
}
