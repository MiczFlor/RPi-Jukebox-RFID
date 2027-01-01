
<!--
Stop Playout Timer Set Form
-->
        <!-- input-group -->          
        <?php
        require_once __DIR__.'/utils/AtJob.php';
        /*
        * Values for pulldown form
        */
        $stoptimervals = array(2,5,10,15,20,30,45,60,120,180,240);
        /*
        * Get sleeptimer value
        */
        $stoptimervalue = exec("sudo atq -q s | awk '{print $5}'");
        if ($stoptimervalue != "") {
            // atq prints local system time: compare with local system time, not the PHP time zone
            $remainingstoptimerselect = \JukeBox\Utils\AtJob::remainingMinutes($stoptimervalue, exec("date +%H:%M:%S")) ?? 0;
        }
        else {
            $remainingstoptimerselect = 0;
        }
        //$remainingstoptimerselect = 10; // debug
        ?>
        <div class="col-md-4 col-sm-6">
            <div class="row" style="margin-bottom:1em;">
              <div class="col-xs-6">
              <h4><?php print $lang['globalStopTimer']; ?></h4>
                <form name='stopplayoutafter' method='post' action='<?php print $_SERVER['PHP_SELF']; ?>'>
                  <div class="input-group my-group">
                    <select id="stopplayoutafter" name="stopplayoutafter" class="selectpicker form-control">
                        <option value='0'><?php print $lang['globalOff']; ?></option>
                    <?php
                    foreach($stoptimervals as $i) {
                        print "
                        <option value='".$i."'";
                        print ">".$i."min</option>";
                    }
                    print "\n";
                    ?>
                    </select> 
                    <span class="input-group-btn">
                        <input type='submit' class="btn btn-default" name='submit' value='<?php print $lang['globalSet']; ?>'/>
                    </span>
                  </div>
                </form>
              </div>
              
              <div class="col-xs-6">
                  <div class="orange c100 p<?php print round($remainingstoptimerselect*100/60); ?>">
                    <span><?php 
                        if($remainingstoptimerselect == 0) {
                            print $lang['globalOff'];
                        } else {
                            print $remainingstoptimerselect."min"; 
                        }
                    ?></span>
                    <div class="slice">
                        <div class="bar"></div>
                        <div class="fill"></div>
                    </div>
                  </div> 
              </div>
            </div><!-- ./row -->
        </div>
        <!-- /input-group -->
