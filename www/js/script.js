//
// Interface
//
var elem = document.documentElement;
function openFullscreen() {
  if (elem.requestFullscreen) {
    elem.requestFullscreen();
  } else if (elem.webkitRequestFullscreen) { /* Safari */
    elem.webkitRequestFullscreen();
  } else if (elem.msRequestFullscreen) { /* IE11 */
    elem.msRequestFullscreen();
  }
}

function closeFullscreen() {
  if (document.exitFullscreen) {
    document.exitFullscreen();
  } else if (document.webkitExitFullscreen) { /* Safari */
    document.webkitExitFullscreen();
  } else if (document.msExitFullscreen) { /* IE11 */
    document.msExitFullscreen();
  }
}

function toggle_fullscreen(e) {

  var background = document.getElementById("background");

  if(!background) {
    background = document.createElement("div");
    background.id = "background";
    document.body.appendChild(background);
  }
  
  if(e.className == "fullscreen") {
    e.className = "";
    background.style.display = "none";
    closeFullscreen();
  }
  else {
    e.className = "fullscreen";
    background.style.display = "block";
    openFullscreen();
  }

}

function set_display(value) {
   var d = new Date();
   var val;
   d.setTime(d.getTime() + (365*24*60*60*1000));
   var expires = "expires="+d.toUTCString();
   if (value == "SimpleOff") {
	   val = "Off";
   } else if (value == "SimpleOn") {
	   val = "Full";
   } else {
	   val = value
   }
   
   document.cookie="display_mode=" + val + "; " + expires;
   document.location.reload(true);
}

function set_stream_mode(value) {
   var d = new Date();
   d.setTime(d.getTime() + (365*24*60*60*1000));
   var expires = "expires="+d.toUTCString();
   
   if (value == "DefaultStream") {
      document.getElementById("toggle_stream").value = "MJPEG-Stream";
   } else {
      document.getElementById("toggle_stream").value = "Default-Stream";
   }
   document.cookie="stream_mode=" + value + "; " + expires;
   document.location.reload(true);
}

function schedule_rows() {
   var sun, day, fixed, mode;
   mode = parseInt(document.getElementById("DayMode").value);
   switch(mode) {
      case 0: sun = 'table-row'; day = 'none'; fixed = 'none'; break;
      case 1: sun = 'none'; day = 'table-row'; fixed = 'none'; break;
      case 2: sun = 'none'; day = 'none'; fixed = 'table-row'; break;
      default: sun = 'table-row'; day = 'table-row'; fixed = 'table-row'; break;
   }
   var rows;
   rows = document.getElementsByClassName('sun');
   for(i=0; i<rows.length; i++) 
      rows[i].style.display = sun;
   rows = document.getElementsByClassName('day');
   for(i=0; i<rows.length; i++) 
      rows[i].style.display = day;
   rows = document.getElementsByClassName('fixed');
   for(i=0; i<rows.length; i++) 
      rows[i].style.display = fixed;
}

function show_value(input) {
  input.nextElementSibling.textContent = input.value;
}

function send_value(cmd, input, scale) {
  if (input.value === "" || !input.checkValidity()) {
    input.reportValidity();
    return;
  }
  send_cmd(cmd + " " + Math.round(input.value * scale));
}

function reset_value(cmd, input) {
  input.value = input.getAttribute("data-default");
  show_value(input);
  send_value(cmd, input, 1);
}

// kind is "image" or "video"
function set_size(select, kind) {
  if (select.value == "") return;
  var size = select.value.split(" ");
  document.getElementById(kind + "_width").value = size[0];
  document.getElementById(kind + "_height").value = size[1];
  set_res();
}

// Show the matching size in the list, or "Custom"
function match_size(select_id, kind) {
  var select = document.getElementById(select_id);
  select.value = document.getElementById(kind + "_width").value + " " + document.getElementById(kind + "_height").value;
  if (select.selectedIndex < 0) select.value = "";
}

function set_res() {
  send_cmd("px " + document.getElementById("video_width").value + " " + document.getElementById("video_height").value + " " + document.getElementById("video_fps").value + " " + document.getElementById("MP4Box_fps").value + " " + document.getElementById("image_width").value + " " + document.getElementById("image_height").value + " " + document.getElementById("fps_divider").value);
  update_preview_delay();
  updatePreview(true);
  match_size("photo_size", "image");
  match_size("video_size", "video");
}

function set_preview() {
  send_cmd("pv " + document.getElementById("quality").value + " " + document.getElementById("width").value + " " + document.getElementById("divider").value);
  update_preview_delay();
}

function set_ag() {
  send_cmd("ag " + document.getElementById("ag_r").value + " " + document.getElementById("ag_b").value);
}

function send_macroUpdate(i, macro) {
  var macrovalue = document.getElementById(macro).value;
  if(!document.getElementById(macro + "_chk").checked) {
	  macrovalue = "-" + macrovalue;
  }
  send_cmd("um " + i + " " + macrovalue);
}

function hashHandler() {
  switch(window.location.hash){
    case '#full':
    case '#fullscreen':
      if (mjpeg_img !== null && document.getElementsByClassName("fullscreen").length == 0) {
        toggle_fullscreen(mjpeg_img);
      }
      break;
    case '#normal':
    case '#normalscreen':
      if (mjpeg_img !== null && document.getElementsByClassName("fullscreen").length != 0) {
        toggle_fullscreen(mjpeg_img);
      }
      break;
  }
}

//
// System shutdow, reboot, settime
//
function sys_shutdown() {
  ajax_status.open("GET", "cmd_func.php?cmd=shutdown", true);
  ajax_status.send();
}

function sys_reboot() {
  ajax_status.open("GET", "cmd_func.php?cmd=reboot", true);
  ajax_status.send();
}

function sys_settime() {
  var strDate = document.getElementById("timestr").value;
  if(strDate.indexOf("-") < 0) {
	  ajax_status.open("GET", "cmd_func.php?cmd=settime&timestr=" + document.getElementById("timestr").value, true);
	  ajax_status.send();
  }
}

//
// MJPEG
//
var mjpeg_img;
var halted = 0;
var previous_halted = 99;
var mjpeg_mode = 0;
var preview_delay = 0;

// The camera makes 10 pictures a second, or 5 while recording.
var picture_file = "cam.jpg?time=";
var picture_asked = 0;
var picture_errors = 0;

function ask_picture() {
  // Nobody is looking, so save the Pi some work.
  if (halted || document.hidden) {
    setTimeout(ask_picture, 500);
    return;
  }
  picture_asked = Date.now();
  mjpeg_img.src = picture_file + picture_asked;
}

function reload_img () {
  picture_errors = 0;
  setTimeout(ask_picture, Math.max(10, preview_delay / 1000 - (Date.now() - picture_asked)));
}

function error_img () {
  // Without the link to the picture, ask PHP for it.
  if (++picture_errors == 3) picture_file = "cam_pic.php?time=";
  setTimeout(ask_picture, 500);
}

function updatePreview(cycle)
{
   if (mjpegmode)
   {
      if (cycle !== undefined && cycle == true)
      {
         mjpeg_img.src = "/updating.jpg";
         setTimeout("mjpeg_img.src = \"cam_pic_new.php?time=\" + new Date().getTime()  + \"&pDelay=\" + preview_delay;", 1000);
         return;
      }
      
      if (previous_halted != halted)
      {
         if(!halted)
         {
            mjpeg_img.src = "cam_pic_new.php?time=" + new Date().getTime() + "&pDelay=" + preview_delay;			
         }
         else
         {
            mjpeg_img.src = "/unavailable.jpg";
         }
      }
	previous_halted = halted;
   }
}

//
// Ajax Status
//
var ajax_status;

if(window.XMLHttpRequest) {
  ajax_status = new XMLHttpRequest();
}
else {
  ajax_status = new ActiveXObject("Microsoft.XMLHTTP");
}

function setButtonState(btn_id, disabled, value, cmd, active) {
  var btn = document.getElementById(btn_id);
  if (!btn) return;
  btn.disabled = disabled;
  btn.value = value;
  btn.classList.toggle("active", !!active);
  btn.onclick = function() {send_cmd(cmd);};
}

function show_status(text, kind) {
  var pill = document.getElementById("status");
  if (!pill) return;
  pill.textContent = text;
  pill.className = "status " + kind;
}

// The status is "halted", "image", or "ready" or "video" with "tl_" in front
// during a timelapse and "md_" during motion detection.
function show_state(state) {
  if (state.substr(0, 5) == "Error") {
    show_status(state, "bad");
    return;
  }
  var photo = state == "image";
  var video = /video$/.test(state);
  var timelapse = /^tl_|^timelapse$/.test(state);
  halted = state == "halted" ? 1 : 0;
  var motion = /md_/.test(state);
  var idle = !halted && !photo;

  setButtonState("image_button", !idle || timelapse, photo ? "Taking photo" : "Take photo", "im", photo);
  // Motion starts and stops its own videos.
  setButtonState("video_button", !idle || motion, video ? "Stop recording" : "Record video", video ? "ca 0" : "ca 1", video);
  setButtonState("timelapse_button", !idle, timelapse ? "Stop timelapse" : "Start timelapse", timelapse ? "tl 0" : "tl 1", timelapse);
  setButtonState("md_button", !idle, motion ? "Stop detecting motion" : "Detect motion", motion ? "md 0" : "md 1", motion);
  setButtonState("halt_button", photo || video || timelapse || motion, halted ? "Start camera" : "Stop camera", halted ? "ru 1" : "ru 0", false);

  if (halted) show_status("Camera off", "off");
  else if (video && motion) show_status("Motion, recording", "busy");
  else if (video) show_status(timelapse ? "Recording and timelapse" : "Recording", "busy");
  else if (timelapse) show_status("Timelapse running", "busy");
  else if (photo) show_status("Taking photo", "busy");
  else if (motion) show_status("Watching for motion", "good");
  else show_status("Live", "good");
}

ajax_status.onreadystatechange = function() {
  if(ajax_status.readyState != 4) return;
  if(ajax_status.status == 200) {
    show_state(ajax_status.responseText);
    updatePreview();
    reload_ajax(ajax_status.responseText);
  } else {
    // The Pi may be restarting: keep trying.
    show_status("No connection", "bad");
    setTimeout(function() {reload_ajax("");}, 3000);
  }
}

function reload_ajax (last) {
  ajax_status.open("GET","status_mjpeg.php?last=" + last,true);
  ajax_status.send();
}

//
// Ajax Commands
//
var ajax_cmd;

if(window.XMLHttpRequest) {
  ajax_cmd = new XMLHttpRequest();
}
else {
  ajax_cmd = new ActiveXObject("Microsoft.XMLHTTP");
}

function encodeCmd(s) {
   return s.replace(/&/g,"%26").replace(/#/g,"%23").replace(/\+/g,"%2B");
}

// Wait for each command to finish: starting another on the same request cancels it.
var cmd_queue = [];
var cmd_busy = false;

function send_cmd (cmd) {
  cmd_queue.push(cmd);
  next_cmd();
}

function next_cmd() {
  if (cmd_busy || cmd_queue.length == 0) return;
  cmd_busy = true;
  ajax_cmd.onloadend = function() {cmd_busy = false; next_cmd();};
  ajax_cmd.open("GET","cmd_pipe.php?cmd=" + encodeCmd(cmd_queue.shift()),true);
  ajax_cmd.send();
}

function update_preview_delay() {
   preview_delay = Math.max(1, parseInt(document.getElementById("divider").value) || 1) * 100000;
}

//
// Init
//
function init(mjpeg, video_fps, divider) {
  mjpeg_img = document.getElementById("mjpeg_dest");
  hashHandler();
  window.onhashchange = hashHandler;
  preview_delay = Math.max(1, divider) * 100000;
  if (mjpeg) {
    mjpegmode = 1;
  } else {
     mjpegmode = 0;
     mjpeg_img.onload = reload_img;
     mjpeg_img.onerror = error_img;
     ask_picture();
  }
  reload_ajax("");
}
