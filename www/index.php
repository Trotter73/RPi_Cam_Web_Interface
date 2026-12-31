<!DOCTYPE html>
<?php
   define('BASE_DIR', dirname(__FILE__));
   require_once(BASE_DIR.'/config.php');
   $config = array();
   $debugString = "";
   $options_mm = array('Average' => 'average', 'Spot' => 'spot', 'Whole picture' => 'matrix');
   $options_em = array('Auto' => 'auto', 'Sports (less blur)' => 'sports', 'Night (longer exposure)' => 'night');
   $options_wb = array('Auto' => 'auto', 'Sun' => 'sun', 'Cloudy' => 'cloudy', 'Tungsten' => 'tungsten', 'Fluorescent' => 'fluorescent', 'Incandescent' => 'incandescent', 'Off (manual)' => 'off');
   $options_ro = array('None' => '0', '90 degrees right' => '90', '180 degrees' => '180', '90 degrees left' => '270');
   $options_fl = array('None' => '0', 'Horizontal' => '1', 'Vertical' => '2', 'Both' => '3');
   $options_bo = array('MP4' => '2', 'Raw H.264' => '0');
   
   function initCamPos() {
      $tr = fopen("pipan_bak.txt", "r");
      if($tr){
         while(($line = fgets($tr)) != false) {
           $vals = explode(" ", $line);
           echo '<script type="text/javascript">init_pt(',$vals[0],',',$vals[1],');</script>';
         }
         fclose($tr);
      }
   }

   function user_buttons() {
      if (!file_exists("userbuttons")) return;
      $buttonString = "";
      $buttonCount = 0;
      foreach (explode("\n", file_get_contents("userbuttons")) as $line) {
         $line = trim($line);
         if ($line == "" || $line[0] == '#' || $buttonCount >= 12) continue;
         $index = array_pad(explode(",", $line), 4, "");
         $className = $index[2] ? $index[2] : "btn btn-primary";
         $buttonString .= '<input id="' . $index[0] . '" type="button" value="' . $index[0] . '" onclick="send_cmd(' . "'sy " . $index[1] . "'" . ')" class="' . $className . '" ' . $index[3] . '>' . "\r\n";
         $buttonCount += 1;
      }
      if ($buttonString != "") echo '<div class="card buttons">' . $buttonString . "</div>\r\n";
   }
   function pan_controls() {
      if (file_exists("pipan_on")) {
         initCamPos();
         $mode = 1;
      } else if (file_exists("servo_on")) {
         $mode = 2;
      } else {
         return;
      }
      echo "<script>set_panmode($mode);</script>";
      echo '<section class="card pad-card"><h2>Pan and tilt</h2><div class="pad">';
      foreach (array('up' => 'Up', 'left' => 'Left', 'right' => 'Right', 'down' => 'Down') as $dir => $label) {
         echo "<button type='button' id='arrow$label' class='pad-$dir' aria-label='$label' onclick='servo_$dir();'>" .
              "<svg viewBox='0 0 24 24' aria-hidden='true'><path d='M6 15l6-6 6 6'/></svg></button>";
      }
      echo '</div></section>';
   }
  
   function pilight_controls() {
      echo '<div class="row"><span class="label">Light</span><span class="field">';
      foreach (array('r' => 'Red', 'g' => 'Green', 'b' => 'Blue') as $id => $label)
         echo "<input type='number' min='0' max='255' id='pilight_$id' value='255' aria-label='$label'>";
      echo '<button type="button" onclick="led_switch();">On/off</button></span></div>';
   }
   function getExtraStyles() {
      foreach (scandir('css') as $file)
         if (substr($file, 0, 3) == 'es_')
            echo "<option value='$file'" . ('css/' . $file == getStyle() ? ' selected' : '') . '>' . substr($file, 3, -4) . '</option>';
   }
   
  
   function makeOptions($options, $selKey) {
      global $config;
      switch ($selKey) {
         case 'flip': 
            $cvalue = (($config['vflip'] == 'true') || ($config['vflip'] == 1) ? 2:0);
            $cvalue += (($config['hflip'] == 'true') || ($config['hflip'] == 1) ? 1:0);
            break;
         case 'MP4Box': 
            $cvalue = $config[$selKey];
            if ($cvalue == 'background') $cvalue = 2;
            break;
         default: $cvalue = $config[$selKey]; break;
      }
      if ($cvalue == 'false') $cvalue = 0;
      else if ($cvalue == 'true') $cvalue = 1;
      foreach($options as $name => $value) {
         if ($cvalue != $value) {
            $selected = '';
         } else {
            $selected = ' selected';
         }
         echo "<option value='$value'$selected>$name</option>";
      }
   }

   // One line of settings: $control is the HTML for the field itself
   function row($label, $control, $hint = '') {
      if ($hint != '') $hint = "<small>$hint</small>";
      echo "<div class='row'><span class='label'>$label$hint</span><span class='field'>$control</span></div>\n";
   }

   function configValue($id, $default = '') {
      global $config;
      return array_key_exists($id, $config) ? $config[$id] : $default;
   }

   // Sends "$cmd value" as soon as the value is changed
   function numberRow($label, $cmd, $id, $min, $max, $default, $hint = '', $scale = 1) {
      $value = htmlspecialchars(configValue($id, $default * $scale) / $scale);
      $step = $scale == 1 ? 1 : 1 / $scale;
      row("<label for='$id'>$label</label>", "<input type='number' id='$id' min='$min' max='$max' step='$step' value='$value' onchange=\"send_value('$cmd', this, $scale)\">", $hint);
   }

   function sliderRow($label, $cmd, $id, $min, $max, $default) {
      $value = htmlspecialchars(configValue($id, $default));
      row("<label for='$id'>$label</label>", "<input type='range' id='$id' min='$min' max='$max' value='$value' data-default='$default' " .
         "oninput='show_value(this)' onchange=\"send_value('$cmd', this, 1)\" ondblclick=\"reset_value('$cmd', this)\"><output for='$id'>$value</output>");
   }

   function selectRow($label, $cmd, $id, $options, $hint = '') {
      ob_start();
      makeOptions($options, $id);
      row("<label for='$id'>$label</label>", "<select id='$id' onchange=\"send_cmd('$cmd ' + this.value)\">" . ob_get_clean() . "</select>", $hint);
   }

   function sizeInput($id, $label) {
      return "<input type='number' id='$id' min='0' aria-label='$label' value='" . htmlspecialchars(configValue($id, 0)) . "' onchange='set_res()'>";
   }

   // What the camera service says about the camera that is fitted
   function cameraInfo() {
      $file = dirname(configValue('status_file', '/dev/shm/mjpeg/status_mjpeg.txt')) . '/camera.json';
      $info = is_readable($file) ? json_decode(file_get_contents($file), true) : null;
      return is_array($info) ? $info : null;
   }

   function photoSizes($info) {
      $w = (int)configValue('image_width', 0);
      $h = (int)configValue('image_height', 0);
      $sizes = array('0 0' => $info ? "Largest ({$info['width']} x {$info['height']})" : 'Largest the camera has');
      if ($info) {
         foreach (array(2 => 'Half', 4 => 'Quarter') as $part => $name) {
            $pw = intdiv($info['width'], $part * 2) * 2;
            $ph = intdiv($info['height'], $part * 2) * 2;
            if ($pw >= 640) $sizes["$pw $ph"] = "$name ($pw x $ph)";
         }
      }
      return sizeOptions($sizes, "$w $h");
   }

   function videoSizes($info) {
      $sizes = array();
      foreach (array(array(1920, 1080, 'Full HD'), array(1280, 720, 'HD'), array(1296, 972, '4:3, widest view'), array(640, 480, 'Small 4:3')) as $size)
         if (!$info || ($size[0] <= $info['video_width'] && $size[1] <= $info['video_height']))
            $sizes["{$size[0]} {$size[1]}"] = "{$size[2]} ({$size[0]} x {$size[1]})";
      return sizeOptions($sizes, (int)configValue('video_width', 1920) . ' ' . (int)configValue('video_height', 1080));
   }

   function sizeOptions($sizes, $current) {
      $html = '';
      foreach ($sizes as $value => $name)
         $html .= "<option value='$value'" . ($value == $current ? ' selected' : '') . ">$name</option>";
      return $html . "<option value=''" . (isset($sizes[$current]) ? '' : ' selected') . ">Custom</option>";
   }
   
   
   function getLoadClass() {
      global $config;
      if(array_key_exists('fullscreen', $config) && $config['fullscreen'] == 1)
         return 'class="fullscreen" ';
      else
         return '';
   }

   function simple_button() {
      global $toggleButton, $userLevel;
      if ($toggleButton != "Off" && $userLevel > USERLEVEL_MIN)
         echo '<button id="toggle_display" type="button" class="quiet" value="' . $toggleButton . '" onclick="set_display(this.value);">' . $toggleButton . ' view</button>';
   }
   if (isset($_POST['extrastyle'])) {
	  $extra = $_POST['extrastyle'];
      if ((strpos($extra, '/') === false) && file_exists('css/' . $extra)) {
		 $fp = fopen(BASE_DIR . '/css/extrastyle.txt', "w");
		 fwrite($fp, $extra);
		 fclose($fp);
	  }
   }

   function getDisplayStyle($context, $userLevel) {
	    global $Simple;
	    if ($Simple == 1) {
			echo 'style="display:none;"';
		} else {
			switch($context) {
				case 'navbar':
					if ((int)$userLevel < (int)USERLEVEL_MEDIUM)
						echo 'style="display:none;"';
					break;
				case 'preview':
					if ((int)$userLevel < (int)USERLEVEL_MINP)
						echo 'style="display:none;"';
					break;
				case 'actions':
					if ((int)$userLevel < (int)USERLEVEL_MEDIUM)
						echo 'style="display:none;"';
					break;
				case 'settings':
					if ((int)$userLevel != (int)USERLEVEL_MAX)
						echo 'style="display:none;"';
					break;
			}
		}
   }

   $toggleButton = "Off";
   $Simple = 0;
   $allowSimple = "SimpleOn";
   if(isset($_COOKIE["display_mode"])) {
      if($_COOKIE["display_mode"] == "Full") {
		 $allowSimple = "SimpleOff";
         $toggleButton = "Simple";
         $Simple = 2;
      } else if($_COOKIE["display_mode"] == "Simple") {
		 $allowSimple = "SimpleOff";
         $toggleButton = "Full";
         $Simple = 1;
      } else {
		 $allowSimple = "SimpleOn";
         $toggleButton = "Off";
         $Simple = 0;
	  }
   }
  
   $streamButton = "MJPEG-Stream";
   $mjpegmode = 0;
   if(isset($_COOKIE["stream_mode"])) {
      if($_COOKIE["stream_mode"] == "MJPEG-Stream") {
         $streamButton = "Default-Stream";
         $mjpegmode = 1;
      }
   }
   $config = readConfig($config, CONFIG_FILE1);
   $config = readConfig($config, CONFIG_FILE2);
   $video_fps = $config['video_fps'];
   $divider = $config['divider'];
   $user = getUser();
   writeLog("Logged in user:" . $user . ":");
   $userLevel =  getUserLevel($user);
   writeLog("UserLevel " . $userLevel);
  ?>

<html lang="en">
   <head>
      <meta charset="utf-8">
      <meta name="viewport" content="width=device-width, initial-scale=1">
      <title><?php echo CAM_STRING; ?></title>
      <link rel="stylesheet" href="css/rpicam.css" />
      <link rel="stylesheet" href="<?php echo getStyle(); ?>" />
      <script src="js/script.js"></script>
      <script src="js/pipan.js"></script>
   </head>
   <body onload="setTimeout('init(<?php echo "$mjpegmode, $video_fps, $divider" ?>);', 100);">
      <?php $camera = cameraInfo(); ?>
      <header class="topbar">
         <h1><?php echo CAM_NAME; ?> <span>on <?php echo HOST_NAME; ?></span></h1>
         <?php if ($camera): ?><span class="camera"><?php echo htmlspecialchars("{$camera['model']}, {$camera['width']} x {$camera['height']}"); ?></span><?php endif; ?>
         <span id="status" class="status" role="status">Connecting</span>
         <?php simple_button(); ?>
      </header>
      <main class="layout">
         <div class="view">
            <div class="picture"><img id="mjpeg_dest" alt="Live view from the camera" <?php echo getLoadClass(); ?>
               <?php if (file_exists("pipan_on")) echo 'ontouchstart="pipan_start()"'; ?> onclick="toggle_fullscreen(this);" src="./loading.jpg"></div>
            <div id="main-buttons" class="capture">
               <input id="image_button" type="button" value="Take photo" class="btn btn-primary" <?php getDisplayStyle('actions', $userLevel); ?>>
               <input id="video_button" type="button" value="Record video" class="btn" <?php getDisplayStyle('actions', $userLevel); ?>>
               <input id="timelapse_button" type="button" value="Start timelapse" class="btn" <?php getDisplayStyle('actions', $userLevel); ?>>
               <input id="md_button" type="button" value="Detect motion" class="btn" <?php getDisplayStyle('settings', $userLevel); ?>>
               <input id="halt_button" type="button" value="Stop camera" class="btn quiet" <?php getDisplayStyle('settings', $userLevel); ?>>
            </div>
         </div>
         <div class="side">
            <?php pan_controls(); ?>
            <nav class="card links" id="secondary-buttons" <?php getDisplayStyle('preview', $userLevel); ?>>
               <a href="preview.php" <?php getDisplayStyle('preview', $userLevel); ?>>Photos and videos</a>
               <a href="schedule.php" <?php getDisplayStyle('settings', $userLevel); ?>>Schedule</a>
            </nav>
            <?php user_buttons(); ?>
            <div class="settings" <?php getDisplayStyle('settings', $userLevel); ?>>
               <details class="card" open>
                  <summary>Picture</summary>
                  <?php
                     sliderRow('Brightness', 'br', 'brightness', 0, 100, 50);
                     sliderRow('Contrast', 'co', 'contrast', -100, 100, 0);
                     sliderRow('Saturation', 'sa', 'saturation', -100, 100, 0);
                     sliderRow('Sharpness', 'sh', 'sharpness', -100, 100, 0);
                     selectRow('White balance', 'wb', 'white_balance', $options_wb);
                     row('Manual colour', "<input type='number' id='ag_r' min='0' aria-label='Red gain' value='" . configValue('autowbgain_r', 150) . "' onchange='set_ag()'>" .
                        "<input type='number' id='ag_b' min='0' aria-label='Blue gain' value='" . configValue('autowbgain_b', 150) . "' onchange='set_ag()'>", 'Red and blue, when white balance is Off');
                     if (!empty($camera['noir'])) {
                        $noir = configValue('noir_tuning') != '';
                        row('<label for="noir">Camera type</label>', '<select id="noir" onchange="send_cmd(\'ni \' + this.value)"><option value="0">Normal</option>' .
                           '<option value="1"' . ($noir ? ' selected' : '') . '>NoIR (no infrared filter)</option></select>', 'Choose NoIR if daylight looks purple');
                     }
                     selectRow('Rotate', 'ro', 'rotation', $options_ro);
                     selectRow('Flip', 'fl', 'flip', $options_fl);
                     if (file_exists("pilight_on")) pilight_controls();
                  ?>
               </details>
               <details class="card">
                  <summary>Exposure</summary>
                  <?php
                     sliderRow('Compensation', 'ec', 'exposure_compensation', -10, 10, 0);
                     selectRow('Mode', 'em', 'exposure_mode', $options_em);
                     selectRow('Metering', 'mm', 'metering_mode', $options_mm);
                     numberRow('ISO', 'is', 'iso', 0, 1600, 0, '0 is automatic');
                     numberRow('Shutter', 'ss', 'shutter_speed', 0, 200000000, 0, 'Microseconds, 0 is automatic');
                  ?>
               </details>
               <details class="card">
                  <summary>Text overlay</summary>
                  <?php
                     selectRow('Show on', 'ov', 'overlay', array('Off' => 'off', 'Photos and videos' => 'saved', 'Live view as well' => 'all'));
                  ?>
                  <div class="row wide"><label class="label" for="annotation">Text<small>%D/%M/%Y is the date and %h:%m:%s the time</small></label>
                     <span class="field"><input type="text" id="annotation" maxlength="120" value="<?php echo htmlspecialchars(configValue('annotation', '%D/%M/%Y %h:%m:%s')); ?>" onchange="send_cmd('an ' + this.value)"></span></div>
                  <?php
                     selectRow('Size', 'os', 'overlay_size', array('Small' => 'small', 'Medium' => 'medium', 'Large' => 'large'));
                     selectRow('Position', 'op', 'overlay_position', array('Bottom' => 'bottom', 'Top' => 'top'));
                  ?>
               </details>
               <details class="card">
                  <summary>Photos and video</summary>
                  <?php
                     row('<label for="photo_size">Photo size</label>', '<select id="photo_size" onchange="set_size(this, \'image\')">' . photoSizes($camera) . '</select>');
                     row('Custom photo size', sizeInput('image_width', 'Photo width') . ' x ' . sizeInput('image_height', 'Photo height'), '0 x 0 is the largest');
                     numberRow('Photo quality', 'qu', 'image_quality', 1, 100, 85, '1 to 100');
                     numberRow('Timelapse every', 'tv', 'tl_interval', 0.1, 3200, 3, 'Seconds', 10);
                     row('<label for="video_size">Video size</label>', '<select id="video_size" onchange="set_size(this, \'video\')">' . videoSizes($camera) . '</select>');
                     row('Custom video size', sizeInput('video_width', 'Video width') . ' x ' . sizeInput('video_height', 'Video height'));
                     row('Frame rate', sizeInput('video_fps', 'Recording frame rate') . ' ' . sizeInput('MP4Box_fps', 'Playback frame rate'), 'Recording and playback, per second');
                     numberRow('Video bitrate', 'bi', 'video_bitrate', 100000, 25000000, 17000000, 'Bits per second');
                     selectRow('Save video as', 'bo', 'MP4Box', $options_bo);
                  ?>
                  <input type="hidden" id="fps_divider" value="<?php echo (int)configValue('fps_divider', 1); ?>">
               </details>
               <details class="card">
                  <summary>Motion detection</summary>
                  <?php
                     sliderRow('Sensitivity', 'ds', 'motion_sensitivity', 1, 100, 50);
                     numberRow('Stop after', 'dq', 'motion_quiet_seconds', 1, 600, 5, 'Seconds without motion');
                  ?>
                  <p class="about">Motion records a video. To take a photo instead, open <a href="schedule.php">Schedule</a> and change the Motion Start command from <code>ca 1</code> to <code>im</code>.</p>
               </details>
               <details class="card">
                  <summary>Live view</summary>
                  <?php
                     foreach (array(array('width', 'Width', 128, 1024, 'Pixels'), array('quality', 'Quality', 1, 100, 'Lower loads faster'), array('divider', 'Slow down by', 1, 16, '1 is the smoothest')) as $f)
                        row("<label for='{$f[0]}'>{$f[1]}</label>", "<input type='number' id='{$f[0]}' min='{$f[2]}' max='{$f[3]}' value='" . configValue($f[0]) . "' onchange='set_preview()'>", $f[4]);
                  ?>
                  <div class="buttons"><button id="toggle_stream" type="button" value="<?php echo $streamButton; ?>" onclick="set_stream_mode(this.value);"><?php echo $mjpegmode ? 'Use still-by-still view' : 'Use MJPEG stream'; ?></button></div>
               </details>
               <details class="card">
                  <summary>System</summary>
                  <form class="row" action="<?php echo ROOT_PHP; ?>" method="POST">
                     <label class="label" for="extrastyle">Colours</label>
                     <span class="field"><select name="extrastyle" id="extrastyle" onchange="this.form.submit()"><?php getExtraStyles(); ?></select></span>
                  </form>
                  <div class="row wide"><label class="label" for="timestr">Date and time</label>
                     <span class="field"><input type="text" id="timestr" value="<?php echo date('d M Y H:i:s'); ?>"><button type="button" onclick="sys_settime();">Set</button></span></div>
                  <?php numberRow('Log length', 'ls', 'log_size', 0, 100000, 5000, 'Lines'); ?>
                  <div class="buttons">
                     <button id="allow_simple" type="button" value="<?php echo $allowSimple; ?>" onclick="set_display(this.value);"><?php echo $allowSimple == 'SimpleOn' ? 'Allow simple view' : 'Turn off simple view'; ?></button>
                     <button id="reset_button" type="button" onclick="if (confirm('Put all camera settings back to their defaults?')) {send_cmd('rs 1'); setTimeout(function() {location.reload();}, 1500);}">Reset settings</button>
                     <button id="reboot_button" type="button" class="btn-danger" onclick="if (confirm('Restart the Raspberry Pi?')) sys_reboot();">Restart Pi</button>
                     <button id="shutdown_button" type="button" class="btn-danger" onclick="if (confirm('Shut down the Raspberry Pi? You will need to turn it on by hand.')) sys_shutdown();">Shut down Pi</button>
                  </div>
                  <p class="about"><a href="https://github.com/Trotter73/RPi_Cam_Web_Interface">RPi Cam Web Interface</a> for Raspberry Pi OS Trixie. <a href="https://elinux.org/RPi-Cam-Web-Interface">Original documentation</a>.</p>
               </details>
            </div>
         </div>
      </main>
      <?php if ($debugString != "") echo "$debugString<br>"; ?>
   </body>
</html>
