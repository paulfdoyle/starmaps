import {compareCursor} from './mars-photo-stops.js';

// Select one event stream before advancing. Advancing each stream separately
// would move twice, consume a later event, or cross an earlier source gap.
export function advanceJourneyStops(track,metres,photos,stereo){
  const photo=photos?.next(track),site=stereo?.next(track);
  if(site&&(!photo||compareCursor(site,photo)<=0)){
    const result=stereo.advance(track,metres);
    if(result.stop){const {stop,...rest}=result;return{...rest,stereoStop:stop};}
    return result;
  }
  return photos?photos.advance(track,metres):track.advance(metres);
}

export function advanceRecordedJourney(track,metres,photos,pauseAtGaps=false){
  const result=advanceJourneyStops(track,metres,photos,null);
  if(result.gap&&!pauseAtGaps){
    const gap=result.gap,from=track.index,to=track.pending;
    track.continueGap();
    return{paused:false,skippedGap:{metres:gap,from_segment:from,to_segment:to}};
  }
  return result;
}
