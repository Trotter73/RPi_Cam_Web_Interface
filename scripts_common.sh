# Shared by install.sh and remove.sh. Sets rpicamdir and web from config.txt.

fail ()
{
   echo
   echo "Stopped: $1"
   exit 1
}

# Sets web to the full folder. Only plain names are accepted, because the scripts
# also delete files there.
set_web_folder ()
{
   rpicamdir="${rpicamdir#/}"
   rpicamdir="${rpicamdir%/}"
   if [ -n "$rpicamdir" ] && ! [[ "$rpicamdir" =~ ^[A-Za-z0-9_-][A-Za-z0-9._-]*(/[A-Za-z0-9_-][A-Za-z0-9._-]*)*$ ]]; then
      fail "the folder name can only have letters, numbers, dots, dashes and underscores."
   fi
   path="${rpicamdir:+/$rpicamdir}"
   web="/var/www$path"
}
