/*
Theme Name: Kimono - Photography Agency
Version: 1.0
Author: WPThemeBooster
Author URL: 
Description: Kimono - Photography Agency
*/
/*	IE 10 Fix*/

(function ($) {
	'use strict';
	
	jQuery(document).ready(function () {

        // Preloader
        setTimeout(function() {
            $('#preloader').addClass('hide');
        }, 1000);

        // Add Menu Item Current Class Auto
        function dynamicCurrentMenuClass(selector) {
            const normalizePath = function (path) {
              const normalized = (path || "/").replace(/\/+$/, "");
              return normalized || "/";
            };
            const currentPath = normalizePath(window.location.pathname);

            selector.find("a").removeAttr("aria-current").each(function () {
              const href = $(this).attr("href");
              if (!href || href.charAt(0) === "#") return;

              const linkPath = normalizePath(new URL(href, window.location.origin).pathname);
              if (linkPath === currentPath) {
                $(this).attr("aria-current", "page").parent("li").addClass("active current");
              }
            });

            selector.children("li").each(function () {
              if ($(this).find("ul .active").length) $(this).addClass("active current");
            });
        }
          
        if ($('.mainnav .main-menu').length) {
            dynamicCurrentMenuClass($('.mainnav .main-menu'));
        }

        // Mobile Responsive Menu 
        var mobileLogoContent = $('header .logo').html();
        var mobileMenuContent = $('.mainnav').html();
        if (!$('.mr_menu .logo').children().length) {
			$('.mr_menu .logo').append(mobileLogoContent);
		}
		$('.mr_menu .mr_navmenu').append(mobileMenuContent);
        $('.mr_menu .mr_navmenu ul.main-menu li.menu-item-has-children').append( $( "<button type='button' class='submenu_opener' aria-label='Toggle submenu' aria-expanded='false'><i class='bi bi-chevron-right'></i></button>" ) );

        // Sub-Menu Open On-Click
        $('.mr_menu ul.main-menu li.menu-item-has-children .submenu_opener').on("click", function(e){
            var isOpen = $(this).parent().toggleClass('nav_open').hasClass('nav_open');
            $(this).attr('aria-expanded', String(isOpen));
            $(this).siblings('ul').slideToggle();
            e.stopPropagation();
            e.preventDefault();
        });
        
        // Active Mobile Responsive Menu : Add Class in body tag
        $('.mr_menu_toggle').on('click', function(e) {
            $('body').addClass('mr_menu_active');
            $('.mr_menu_close').trigger('focus');
            e.stopPropagation();
            e.preventDefault();
        });
        $('.mr_menu_close').on('click', function(e) {
            $('body').removeClass('mr_menu_active');
            $('.mr_menu_toggle').trigger('focus');
            e.stopPropagation();
            e.preventDefault();
        });

        // Overlay Navigation
        $('.overlay_menu .overlay_navmenu').append(mobileMenuContent);
        $('.overlay_menu .overlay_navmenu ul.main-menu li.menu-item-has-children').append( $( "<span class='submenu_opener'><i class='bi bi-chevron-right'></i></span>" ) );

        // Sub-Menu Open On-Click
        $('.overlay_menu ul.main-menu li.menu-item-has-children .submenu_opener').on("click", function(e){
            $(this).parent().toggleClass('nav_open');
            $(this).siblings('ul').slideToggle();
            e.stopPropagation();
            e.preventDefault();
        });

        // Active Mobile Responsive Menu : Add Class in body tag
        $('.overlay_menu_toggle').on('click', function(e) {
            $('body').addClass('overlay_menu_active');
            e.stopPropagation();
            e.preventDefault();
        });

        $('.overlay_menu_close').on('click', function(e) {
            $('body').removeClass('overlay_menu_active');
            e.stopPropagation();
            e.preventDefault();
        });
        
        // $('body').on('click', function(e) {
        //     $('body').removeClass('mr_menu_active');
        //     e.stopPropagation();
        //     e.preventDefault();
        // });




        // LumisPixel account dropdown and placeholder links
        $('[data-placeholder-link]').on('click', function(e) {
            e.preventDefault();
        });

        $('.nav-user-trigger').on('click', function(e) {
            var $trigger = $(this);
            var $menu = $trigger.closest('.nav-user-menu');
            var isOpen = $menu.hasClass('is-open');
            $('.nav-user-menu').removeClass('is-open').find('.nav-user-trigger').attr('aria-expanded', 'false');
            $menu.toggleClass('is-open', !isOpen);
            $trigger.attr('aria-expanded', String(!isOpen));
            e.stopPropagation();
        });

        $(document).on('click', function() {
            $('.nav-user-menu').removeClass('is-open').find('.nav-user-trigger').attr('aria-expanded', 'false');
        });

        $(document).on('keydown', function(e) {
            if (e.key === 'Escape') {
                $('.nav-user-menu.is-open').removeClass('is-open').find('.nav-user-trigger').attr('aria-expanded', 'false').trigger('focus');
                if ($('body').hasClass('mr_menu_active')) {
                    $('body').removeClass('mr_menu_active');
                    $('.mr_menu_toggle').trigger('focus');
                }
                if ($('.aside_info_wrapper').hasClass('show')) {
                    $('.aside_open').removeClass('close').attr('aria-expanded', 'false').trigger('focus');
                    $('.aside_info_wrapper').removeClass('show');
                }
            }
        });

        // LumisPixel pricing preview billing toggle (presentational only; no checkout or persistence).
        $('[data-lumis-pricing] [data-billing-option]').on('click', function() {
            var $button = $(this);
            var billing = $button.data('billing-option');
            var $section = $button.closest('[data-lumis-pricing]');

            $section.find('[data-billing-option]').removeClass('is-active').attr('aria-pressed', 'false');
            $button.addClass('is-active').attr('aria-pressed', 'true');

            $section.find('[data-monthly-price]').each(function() {
                var $price = $(this);
                $price.text(billing === 'annual' ? $price.data('annual-price') : $price.data('monthly-price'));
            });
        });

        // Aside info bar
        $('.aside_open').on("click", function(e) {
            e.preventDefault();
            $(this).addClass('close').attr('aria-expanded', 'true');
            $('.aside_info_wrapper').addClass('show');
            $('.aside_close').trigger('focus');
        });
        $('.aside_close').on("click", function(e) {
            e.preventDefault();
            $('.aside_open').removeClass('close').attr('aria-expanded', 'false').trigger('focus');
            $('.aside_info_wrapper').removeClass('show');
        });

        // Toggle Header Search
        $('.header_search .form-control-submit').on("click", function() {
            $('.open_search').toggleClass('active');
        });

        // Sticky Header
        var isClientDashboard = document.body.classList.contains("lumis-client-dashboard-page");
        // The client hub has a semantic content header, not another site navbar.
        var header = $(isClientDashboard ? "header.header" : "header").not("[data-lpp-navigation]");
        var body = $("body");
        var usesTransparentHeroNav = body.hasClass("page-home");
        function setNavbarState() {
            var scroll = $(window).scrollTop();

            if (!usesTransparentHeroNav) {
                header.addClass("navbar--sticky").removeClass("navbar--transparent");
                if (scroll >= 50) {
                    header.addClass("sticky");
                } else {
                    header.removeClass("sticky");
                }
            } else if (scroll >= 50) {
                header.addClass("sticky navbar--sticky").removeClass("navbar--transparent");
            } else {
                header.removeClass("sticky navbar--sticky").addClass("navbar--transparent");
            }
        }
        setNavbarState();
        $(window).scroll(setNavbarState);

        // Client dashboard needs navigation/account controls above, but has
        // no marketing carousel, countdown, masonry, datepicker or cart.
        // Keep the shared scroll handler and accessible back-to-top action.
        if (isClientDashboard) {
            $(".totop a").on("click", function(e) {
                e.preventDefault();
                window.scrollTo({top: 0, behavior: window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "instant" : "smooth"});
            });
            return;
        }


        // Do not start decorative reveal animations for public visitors
        // who have requested reduced motion. Private/legacy behavior is unchanged.
        const publicShell = document.body.hasAttribute('data-lpp-public-shell');
        const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)');
        if (!publicShell || !reducedMotion.matches) new WOW().init();
        
        /* FULLSCREEN SWIPER*/
        $(window).resize(function(){
            var height = $(window).height();
            // var width  = $(window).width();
            $(' .wptb-slider.style2 .swiper-container, .wptb-slider.style3 .swiper-container,.wptb-slider.style5 .swiper-container').height(height);
            $('.wptb-slider.style2 .swiper-slide, .wptb-slider.style3 .swiper-slide, .wptb-slider.style5 .swiper-slide').height(height);
            // $('.wptb-slider .swiper-container, .wptb-slider .swiper-slide').width(width);

        })
        $(window).resize(); 


        // Main Slider One
        var SwiperSliderOne = new Swiper('.wptb-swiper-slider-one', {
            loop: true,
            autoplay: {
                delay: 3000,
            },
            effect: 'fade',
            autoHeight: true,
            speed: 2500,
            slidesPerView: 1,
            spaceBetween: 35,
            // mousewheel: true,
            // centeredSlides: true,
            pagination: {
                el: '.swiper-pagination',
                clickable: true,
            },
            navigation: {
                nextEl: '.swiper-button-next',
                prevEl: '.swiper-button-prev',
                clickable: true,
            },
        });

        // Slider Two
        var SwiperSliderTwo = new Swiper('.wptb-swiper-slider-two', {
            loop: true,
            autoplay: {
                delay: 3000,
            },
            effect: 'fade',
            autoHeight: true,
            speed: 2500,
            slidesPerView: 1,
            spaceBetween: 35,
            // mousewheel: true,
            // centeredSlides: true,
            pagination: {
                el: '.swiper-pagination',
                clickable: true,
            },
            navigation: {
                nextEl: '.swiper-button-next',
                prevEl: '.swiper-button-prev',
                clickable: true,
            },
        });

        // Homepage hero: seven-second autoplay with interaction pauses.
        var homepageHero = document.querySelector('.page-home .wptb-swiper-slider-three');
        var heroMotion = window.matchMedia('(prefers-reduced-motion: reduce)');
        var SwiperSliderThree = new Swiper('.wptb-swiper-slider-three', {
            loop: true,
            autoplay: homepageHero ? {
                enabled: !heroMotion.matches,
                delay: 7000,
                disableOnInteraction: false,
            } : false,
            effect: 'fade',
            autoHeight: true,
            speed: 2500,
            slidesPerView: 1,
            spaceBetween: 35,
            pagination: {
                el: '.swiper-pagination',
                clickable: true,
            },
            navigation: {
                nextEl: '.swiper-button-next',
                prevEl: '.swiper-button-prev',
                clickable: true,
            },
        });

        if (homepageHero && SwiperSliderThree.autoplay) {
            var heroRegion = homepageHero.closest('.wptb-slider');
            var heroHovered = false;
            var heroCanHover = window.matchMedia('(hover: hover) and (pointer: fine)');
            var heroTouched = false;
            var updateHeroAutoplay = function () {
                var focused = heroRegion.querySelector(':focus-visible') !== null;
                if (heroMotion.matches || document.hidden || heroHovered || heroTouched || focused) {
                    SwiperSliderThree.autoplay.stop();
                } else {
                    SwiperSliderThree.params.autoplay.delay = 7000;
                    SwiperSliderThree.autoplay.start();
                }
            };
            heroRegion.addEventListener('mouseenter', function () { heroHovered = heroCanHover.matches; updateHeroAutoplay(); });
            heroRegion.addEventListener('mouseleave', function () { heroHovered = false; updateHeroAutoplay(); });
            heroRegion.addEventListener('focusin', updateHeroAutoplay);
            heroRegion.addEventListener('focusout', function () { setTimeout(updateHeroAutoplay, 0); });
            heroRegion.addEventListener('touchstart', function () { heroTouched = true; updateHeroAutoplay(); }, { passive: true });
            var releaseHeroTouch = function () { heroTouched = false; updateHeroAutoplay(); };
            heroRegion.addEventListener('touchend', releaseHeroTouch, { passive: true });
            heroRegion.addEventListener('touchcancel', releaseHeroTouch, { passive: true });
            document.addEventListener('visibilitychange', updateHeroAutoplay);
            if (heroMotion.addEventListener) {
                heroMotion.addEventListener('change', updateHeroAutoplay);
            } else {
                heroMotion.addListener(updateHeroAutoplay);
            }
            updateHeroAutoplay();
        }

        // Slider Four
        var SwiperSliderFour = new Swiper('.wptb-swiper-slider-four', {
            loop: true,
            autoplay: {
                delay: 3000,
            },
            autoHeight: true,
            speed: 2500,
            slidesPerView: 1,
            spaceBetween: 0,
            centeredSlides: true,
            grabCursor: true,
            pagination: {
                el: '.swiper-pagination',
                clickable: true,
            },
            navigation: {
                nextEl: '.swiper-button-next',
                prevEl: '.swiper-button-prev',
                clickable: true,
            },
            breakpoints: {
                600: {
                  slidesPerView: 2,
                },
                991: {
                    slidesPerView: 3,
                },
                1400: {
                  slidesPerView: 4,
                },
            }
        });

        // Slider Five
        var SwiperSliderFive = new Swiper('.wptb-swiper-slider-five', {
            loop: true,
            autoplay: {
                delay: 3000,
            },
            effect: 'fade',
            autoHeight: true,
            speed: 2500,
            slidesPerView: 1,
            spaceBetween: 30,
            pagination: {
                el: '.swiper-pagination',
                clickable: true,
            },
            navigation: {
                nextEl: '.swiper-button-next',
                prevEl: '.swiper-button-prev',
                clickable: true,
            },
        });

        // Slider Six
        var SwiperSliderSix = new Swiper('.wptb-swiper-slider-six', {
            loop: true,
            autoplay: {
                delay: 3000,
            },
            effect: 'slide',
            speed: 2500,
            slidesPerView: "auto",
            spaceBetween: 35,
            mousewheel: true,
            pagination: {
                el: '.swiper-pagination',
                clickable: true,
            },
            navigation: {
                nextEl: '.swiper-button-next',
                prevEl: '.swiper-button-prev',
                clickable: true,
            },
        });

        // Slider Seven
        var SwiperSliderSevenThumbs = new Swiper('.wptb-swiper-slider-seven-thumbs', {
            loop: true,
            autoplay: {
                delay: 3000,
            },
            speed: 1000,
            slidesPerView: 5,
            spaceBetween: 0,
            centeredSlides: true,
            freeMode: true,
            watchSlidesProgress: true,
            slideToClickedSlide: false,
            direction: "vertical",
            pagination: {
                el: '.swiper-pagination',
                clickable: true,
            },
            navigation: {
                nextEl: '.swiper-button-next',
                prevEl: '.swiper-button-prev',
                clickable: true,
            },
        });
        var SwiperSliderSeven = new Swiper('.wptb-swiper-slider-seven', {
            loop: true,
            autoplay: {
                delay: 3000,
            },
            effect: 'fade',
            speed: 1000,
            slidesPerView: "1",
            spaceBetween: 30,
            centeredSlides: true,
            pagination: {
                el: '.swiper-pagination',
                clickable: true,
            },
            navigation: {
                nextEl: '.swiper-button-next',
                prevEl: '.swiper-button-prev',
                clickable: true,
            },
            
            thumbs: {
                swiper: SwiperSliderSevenThumbs,
            },
        });

        // $('.swiper-pagination-bullet').on('mouseover', function() {
        //     $(this).trigger( "click" );
        // });
        
        // SwiperSliderSeven.controller.control = SwiperSliderSevenThumbs;
        // SwiperSliderSevenThumbs.controller.control = SwiperSliderSeven;
        
        // $('.wptb-swiper-slider-seven-thumbs .swiper-slide:not(".swiper-slide-active") .wptb-slider--item .wptb-item--title span').on('mouseover', function() {
        //     // SwiperSliderSeven.slideTo($(this).index());
        //     $( '.swiper-pagination-bullet' ).trigger( "click" );
        // })
        

        // Slider Eight
        var SwiperSliderEight = new Swiper('.wptb-swiper-slider-eight', {
            loop: true,
            // autoplay: {
            //     delay: 3000,
            // },
            // autoHeight: true,
            effect: "slide",
            speed: 2500,
            slidesPerView: "1",
            spaceBetween: 0,
            pagination: {
                el: '.swiper-pagination',
                clickable: true,
            },
            navigation: {
                nextEl: '.swiper-button-next',
                prevEl: '.swiper-button-prev',
                clickable: true,
            },
            breakpoints: {
                1200: {
                    centeredSlides: true,
                    slidesPerView: "1.5",
                },
            }
        });


        // Slider Nine
        var SwiperSliderNine = new Swiper('.wptb-swiper-slider-nine', {
            loop: true,
            autoplay: {
                delay: 3000,
            },
            autoHeight: true,
            speed: 2500,
            slidesPerView: 1,
            spaceBetween: 0,
            centeredSlides: true,
            pagination: {
                el: '.swiper-pagination',
                clickable: true,
            },
            navigation: {
                nextEl: '.swiper-button-next',
                prevEl: '.swiper-button-prev',
                clickable: true,
            },
            breakpoints: {
                600: {
                  slidesPerView: 2,
                },
                991: {
                    slidesPerView: 3,
                },
                1200: {
                  slidesPerView: 3,
                },
            }
        });

        // Slider Ten
        var SwiperSliderTenThumbs = new Swiper('.wptb-swiper-slider-ten-thumbs', {
            loop: true,
            autoplay: {
                delay: 3000,
            },
            slidesPerView: 1,
            spaceBetween: 10,
            centeredSlides: true,
            freeMode: true,
            watchSlidesProgress: true,
            pagination: {
                el: '.swiper-pagination',
                clickable: true,
            },
            navigation: {
                nextEl: '.swiper-button-next',
                prevEl: '.swiper-button-prev',
                clickable: true,
            },
            breakpoints: {
                600: {
                  slidesPerView: 3,
                },
                992: {
                  slidesPerView: 4,
                },
                1200: {
                  slidesPerView: 5,
                },
                
                1400: {
                    slidesPerView: 7,
                },
            }
        });

        // Slider Ten
        var SwiperSliderTen = new Swiper('.wptb-swiper-slider-ten', {
            loop: true,
            autoplay: {
                delay: 3000,
            },
            autoHeight: true,
            effect: "cube",
            speed: 2500,
            slidesPerView: 1,
            spaceBetween: 35,
            centeredSlides: true,
            pagination: {
                el: '.swiper-pagination',
                clickable: true,
            },
            navigation: {
                nextEl: '.swiper-button-next',
                prevEl: '.swiper-button-prev',
                clickable: true,
            },
            thumbs: {
                swiper: SwiperSliderTenThumbs,
            },
        });

        // Slider Tweleve
        var SwiperSlidertwelve = new Swiper('.wptb-swiper-slider-twelve', {
            loop: true,
            autoplay: {
                delay: 3000,
            },
            autoHeight: true,
            speed: 2500,
            slidesPerView: 1,
            spaceBetween: 25,
            // centeredSlides: true,
            pagination: {
                el: '.swiper-pagination',
                clickable: true,
            },
            navigation: {
                nextEl: '.swiper-button-next',
                prevEl: '.swiper-button-prev',
                clickable: true,
            },
            breakpoints: {
                600: {
                  slidesPerView: 1.5,
                },
                991: {
                    slidesPerView: 2,
                },
                1200: {
                  slidesPerView: 3,
                },
            }
        });

        // Slider Thirteen
        var SwiperSliderThirteen = new Swiper('.wptb-swiper-slider-thirteen', {
            loop: true,
            autoplay: {
                delay: 3000,
            },
            autoHeight: true,
            effect: "creative",
            creativeEffect: {
                prev: {
                    //   shadow: true,
                    origin: "left center",
                    translate: ["-5%", 0, -200],
                    rotate: [0, 100, 0],
                },
                next: {
                    origin: "right center",
                    translate: ["5%", 0, -200],
                    rotate: [0, -100, 0],
                },
              },
            speed: 2500,
            slidesPerView: 1,
            spaceBetween: 35,
            centeredSlides: true,
            pagination: {
                el: '.swiper-pagination',
                clickable: true,
            },
            navigation: {
                nextEl: '.swiper-button-next',
                prevEl: '.swiper-button-prev',
                clickable: true,
            },
        });

        // Slider Fourteen
        var SwiperSliderFourteen = new Swiper('.wptb-swiper-slider-fourteen', {
            loop: true,
            autoplay: {
                delay: 3000,
            },
            autoHeight: true,
            effect: "creative",
            creativeEffect: {
                prev: {
                    //   shadow: true,
                    translate: [0, 0, -400],
                },
                next: {
                    translate: ["100%", 0, 0],
                },
            },
            speed: 2500,
            slidesPerView: "1",
            spaceBetween: 0,
            // centeredSlides: true,
            pagination: {
                el: '.swiper-pagination',
                clickable: true,
            },
            navigation: {
                nextEl: '.swiper-button-next',
                prevEl: '.swiper-button-prev',
                clickable: true,
            },
        });

        // Slider Fifteen
        var SwiperSliderFifteen = new Swiper('.wptb-swiper-slider-fifteen', {
            loop: true,
            autoplay: {
                delay: 3000,
            },
            effect: "coverflow",
            autoHeight: true,
            speed: 2500,
            slidesPerView: 1,
            spaceBetween: 0,
            centeredSlides: true,
            grabCursor: true,
            pagination: {
                el: '.swiper-pagination',
                clickable: true,
            },
            navigation: {
                nextEl: '.swiper-button-next',
                prevEl: '.swiper-button-prev',
                clickable: true,
            },
            breakpoints: {
                600: {
                  slidesPerView: 2,
                },
                991: {
                    slidesPerView: 3,
                },
                1400: {
                  slidesPerView: 4,
                },
            }
        });

        // Slider Sixteen
        var SwiperSliderSix = new Swiper('.wptb-swiper-slider-sixteen', {
            loop: true,
            autoplay: {
                delay: 3000,
            },
            // autoHeight: true,
            speed: 2500,
            slidesPerView: "1",
            spaceBetween: 40,
            // centeredSlides: true,
            pagination: {
                el: '.swiper-pagination',
                clickable: true,
            },
            navigation: {
                nextEl: '.swiper-button-next',
                prevEl: '.swiper-button-prev',
                clickable: true,
            },
        });

        // Slider Seventeen
        var SwiperSliderSeventeen = new Swiper('.wptb-swiper-slider-seventeen', {
            loop: false,
            autoplay: {
                delay: 3000,
            },
            modules: [SwiperGL],
            speed: 1200,
            effect: "gl",
            pagination: {
                el: '.swiper-pagination',
                clickable: true,
            },
            navigation: {
                nextEl: '.swiper-button-next',
                prevEl: '.swiper-button-prev',
                clickable: true,
            },
        });

        // Slider Fourteen
        var SwiperSliderTwentyOne = new Swiper('.wptb-swiper-slider-twentyone', {
            loop: true,
            autoplay: {
                delay: 3000,
            },
            autoHeight: true,
            effect: "creative",
            creativeEffect: {
                prev: {
                    //   shadow: true,
                    translate: [0, 0, -400],
                },
                next: {
                    translate: ["100%", 0, 0],
                },
            },
            speed: 2500,
            slidesPerView: "1",
            spaceBetween: 0,
            // centeredSlides: true,
            pagination: {
                el: '.swiper-pagination',
                clickable: true,
            },
            navigation: {
                nextEl: '.swiper-button-next',
                prevEl: '.swiper-button-prev',
                clickable: true,
            },
            on: {
                init: function () {
                  console.log('swiper initialized');
                  var currentVideo =  $("[data-swiper-slide-index=" + this.realIndex + "]").find("video");
                  currentVideo.trigger('play');
                },
            },
        });
        /* GET ALL VIDEOS */
        var sliderVideos = $(".wptb-swiper-slider-twentyone video");

        /* SWIPER API - Event will be fired after animation to other slide (next or previous) */
        SwiperSliderTwentyOne.on('slideChange', function () {
            console.log('slide changed');
            /* stop all videos  */
            sliderVideos.each(function( index ) {
                this.currentTime = 0;
            });

            /* SWIPER GET CURRENT AND PREV SLIDE (AND The VIDEO INSIDE) */
            var prevVideo =  $(`[data-swiper-slide-index="${this.previousIndex}]"`).find("video");
            var currentVideo =  $(`[data-swiper-slide-index="${this.realIndex}"]`).find("video");
            prevVideo.trigger('stop');
            currentVideo.trigger('play');
        });

        
        // Imagebox One
        var SwiperImagebox = new Swiper('.swiper-imagebox', {
            loop: true,
            autoplay: {
                delay: 3000,
            },
            speed: 1500,
            slidesPerView: 1,
            spaceBetween: 0,            
            // navigation: {
            //     nextEl: '.swiper-button-next',
            //     prevEl: '.swiper-button-prev',
            // },
            pagination: {
                el: '.swiper-pagination',
                clickable: true
            },
            breakpoints: {
                600: {
                  slidesPerView: 2,
                },
                992: {
                  slidesPerView: 3,
                },
                1400: {
                  slidesPerView: 4,
                },
            }
        });

        // Testimonial One
        var SwiperTestimonial = new Swiper('.swiper-testimonial', {
            loop: true,
            autoplay: {
                delay: 3000,
            },
            speed: 1500,
            slidesPerView: 1,
            spaceBetween: 30,            
            navigation: {
                nextEl: '.swiper-button-next',
                prevEl: '.swiper-button-prev',
            },
            pagination: {
                el: '.swiper-pagination',
                clickable: true
            },
            breakpoints: {
                768: {
                  slidesPerView: 1,
                },
            }
        });

        // Testimonial Two
        var SwiperTestimonialTwo = new Swiper('.swiper-testimonial2', {
            loop: true,
            autoplay: {
                delay: 3000,
            },
            speed: 1500,
            slidesPerView: 1,
            spaceBetween: 30,            
            // navigation: {
            //     nextEl: '.swiper-button-next',
            //     prevEl: '.swiper-button-prev',
            // },
            pagination: {
                el: '.swiper-pagination',
                clickable: true
            },
            breakpoints: {
                768: {
                  slidesPerView: 1,
                },

                1200: {
                    slidesPerView: 3,
                  },
            }
        });

        // Clients Logo One
        var SwiperClients = new Swiper('.swiper-clients', {
            loop: true,
            autoplay: {
                delay: 3000,
            },
            speed: 1500,
            slidesPerView: 1,
            spaceBetween: 30,            
            // navigation: {
            //     nextEl: '.swiper-button-next',
            //     prevEl: '.swiper-button-prev',
            // },
            pagination: {
                el: '.swiper-pagination',
                clickable: true
            },
            breakpoints: {
                400: {
                  slidesPerView: 2,
                },
                576: {
                    slidesPerView: 3,
                },
                992: {
                    slidesPerView: 5,
                },
            }
        });

        // Clients Logo Two
        var SwiperClients = new Swiper('.swiper-clients2', {
            loop: true,
            autoplay: {
                delay: 3000,
            },
            speed: 1500,
            slidesPerView: 1,
            spaceBetween: 0,            
            // navigation: {
            //     nextEl: '.swiper-button-next',
            //     prevEl: '.swiper-button-prev',
            // },
            pagination: {
                el: '.swiper-pagination',
                clickable: true
            },
            breakpoints: {
                400: {
                  slidesPerView: 2,
                },
                576: {
                    slidesPerView: 3,
                },
                992: {
                    slidesPerView: 5,
                },
                1200: {
                    slidesPerView: 6,
                },
            }
        });

        // Team
        var SwiperTeam = new Swiper('.swiper-team', {
            loop: true,
            autoplay: {
                delay: 3000,
            },
            speed: 1500,
            slidesPerView: 1,
            spaceBetween: 22,
            navigation: {
                nextEl: '.lumis-photographer-discovery .swiper-button-next',
                prevEl: '.lumis-photographer-discovery .swiper-button-prev',
            },
            pagination: {
                el: '.swiper-pagination',
                clickable: true
            },
            centeredSlides: false,
            watchOverflow: true,
            breakpoints: {
                768: {
                    slidesPerView: 2,
                    spaceBetween: 22,
                },
                1024: {
                    slidesPerView: 3,
                    spaceBetween: 24,
                },
                1600: {
                    slidesPerView: 4,
                    spaceBetween: 24,
                },
            }
        });
        
        // Blog
        var SwiperBlog = new Swiper('.swiper-blog', {
            loop: true,
            autoplay: {
                delay: 3000,
            },
            speed: 1500,
            slidesPerView: 1,
            spaceBetween: 30,            
            // navigation: {
            //     nextEl: '.swiper-button-next',
            //     prevEl: '.swiper-button-prev',
            // },
            pagination: {
                el: '.swiper-pagination',
                clickable: true
            },
            breakpoints: {
                768: {
                  slidesPerView: 2,
                },
                992: {
                  slidesPerView: 2,
                },
            }
        });

        // Gallery
        var SwiperGalleryLeft = new Swiper('.swiper-gallery-left', {
            loop: true,
            // autoplay: {
            //     delay: 3000,
            // },
            speed: 1500,
            slidesPerView: 3,
            direction: 'vertical',
            mousewheel: true,
            spaceBetween: 30,            
            navigation: {
                nextEl: '.swiper-button-next',
                prevEl: '.swiper-button-prev',
            },
            pagination: {
                el: '.swiper-pagination',
                clickable: true
            },
        });

        var SwiperGalleryRight = new Swiper('.swiper-gallery-right', {
            loop: true,
            // autoplay: {
            //     delay: 3000,
            // },
            speed: 1500,
            slidesPerView: 3,
            centeredSlides: true,
            direction: 'vertical',
            mousewheel: true,
            spaceBetween: 30,            
            navigation: {
                nextEl: '.swiper-button-next',
                prevEl: '.swiper-button-prev',
            },
            pagination: {
                el: '.swiper-pagination',
                clickable: true
            },
        });

        // Gallery
        var SwiperGallery = new Swiper('.swiper-gallery', {
            loop: true,
            // autoplay: {
            //     delay: 3000,
            // },
            speed: 1500,
            slidesPerView: 1,
            spaceBetween: 25,
            centeredSlides: true,       
            navigation: {
                nextEl: '.swiper-button-next',
                prevEl: '.swiper-button-prev',
            },
            pagination: {
                el: '.swiper-pagination',
                clickable: true
            },
        });
        
        // Gallery
        $('.swiper-gallery-two').each(function () {
            var $gallery = $(this);
            var prefersReducedMotion = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
            var isLoginWorkflow = $gallery.hasClass('workflow-carousel--login');
            var galleryOptions = isLoginWorkflow ? {
                loop: true,
                speed: prefersReducedMotion ? 0 : 900,
                slidesPerView: 'auto',
                spaceBetween: 24,
                centeredSlides: true,
                grabCursor: true,
                watchSlidesProgress: true,
                keyboard: {
                    enabled: true,
                },
                autoplay: prefersReducedMotion ? false : {
                    delay: 6500,
                    disableOnInteraction: false,
                    pauseOnMouseEnter: true,
                },
                navigation: {
                    nextEl: $gallery.find('.swiper-button-next')[0],
                    prevEl: $gallery.find('.swiper-button-prev')[0],
                },
                pagination: {
                    el: $gallery.find('.swiper-pagination')[0],
                    clickable: true
                },
                breakpoints: {
                    768: {
                        spaceBetween: 28,
                    },
                    1200: {
                        spaceBetween: 68,
                    },
                }
            } : {
                loop: true,
                // autoplay: {
                //     delay: 3000,
                // },
                speed: 1500,
                slidesPerView: 1,
                spaceBetween: 30,
                centeredSlides: false,
                navigation: {
                    nextEl: $gallery.find('.swiper-button-next')[0],
                    prevEl: $gallery.find('.swiper-button-prev')[0],
                },
                pagination: {
                    el: $gallery.find('.swiper-pagination')[0],
                    clickable: true
                },
                breakpoints: {
                    992: {
                      slidesPerView: 2,
                      spaceBetween: 30,
                      centeredSlides: false,
                    },
                    1200: {
                        slidesPerView: 2,
                        spaceBetween: 85,
                        centeredSlides: true,
                      },
                }
            };

            var gallerySwiper = new Swiper(this, galleryOptions);

            if (isLoginWorkflow && gallerySwiper.autoplay) {
                $gallery.on('focusin', function () {
                    gallerySwiper.autoplay.stop();
                });

                $gallery.on('focusout', function () {
                    if (!prefersReducedMotion) {
                        gallerySwiper.autoplay.start();
                    }
                });
            }
        });

        // Landing Innerpages
        var SwiperInnerpages = new Swiper('.swiper-innerpages', {
            loop: true,
            autoplay: {
                delay: 3000,
            },
            speed: 1500,
            slidesPerView: 1,
            spaceBetween: 0, 
            breakpoints: {
                600: {
                  slidesPerView: 2,
                },
                992: {
                  slidesPerView: 3,
                  spaceBetween: 30, 
                },
                1400: {
                  slidesPerView: 4,
                  spaceBetween: 40, 
                },
            }
        });

        // Liquid Distortion
        // var myAnimation = new hoverEffect({
        //     parent: document.querySelector('.liquid-distortion'),
        //     intensity: 0.3,
        //     image1: '../img/slider/10.jpg',
        //     image2: '../img/slider/11.jpg',
        //     displacementImage: '../img/slider/displacement/1.jpg'
        // });
        

        // Odometer
        $('.odometer').appear();
        $('.odometer').appear(function(){
            var odo = $(".odometer");
            odo.each(function() {
                var countNumber = $(this).attr("data-count");
                $(this).html(countNumber);
            });
            window.odometerOptions = {
                format: 'd',
            };
        });


        // Alternate Hover/Active
        $('.wptb-image-box1, .wptb-image-box2, .wptb-blog-grid1, .wptb-packages1, .wptb-icon-box2, .wptb-icon-box5, .wptb-icon-box7, .wptb-award-list .wptb-item, .wptb-features .wptb-item').on("mouseenter", function(){     
            $('.wptb-image-box1, .wptb-image-box2, .wptb-blog-grid1, .wptb-packages1, .wptb-icon-box2, .wptb-icon-box5, .wptb-icon-box7, .wptb-award-list .wptb-item, .wptb-features .wptb-item').removeClass('active');    
        }).on('mouseleave',  function(){ 
            $('.wptb-image-box1.highlight, .wptb-image-box2.highlight, .wptb-blog-grid1.highlight, .wptb-packages1.highlight, .wptb-icon-box2.highlight, .wptb-icon-box5.highlight, .wptb-icon-box7.highlight, .wptb-award-list .wptb-item.highlight, .wptb-features .wptb-item.highlight').addClass('active');     
        });

        // Keep the LumisPixel workflow reveal in sync for mouse, keyboard, and touch.
        $('.lumis-how-it-works, .lumis-get-started-paths').each(function(){
            var $workflow = $(this);
            var $workflowItems = $workflow.find('.wptb-features .wptb-item');

            function activateWorkflowItem($item) {
                $workflowItems.removeClass('active');
                $workflowItems.find('.wptb-item--features-holder a').removeAttr('aria-current');
                $item.addClass('active');
                $item.find('.wptb-item--features-holder a').attr('aria-current', 'step');
            }

            $workflowItems.on('mouseenter focusin', function(){
                activateWorkflowItem($(this));
            });

            $workflowItems.find('.wptb-item--features-holder a').on('click', function(event){
                event.preventDefault();
                activateWorkflowItem($(this).closest('.wptb-item'));
            });

            $workflowItems.on('mouseleave', function(){
                if (!$workflow.find(':focus').length) {
                    activateWorkflowItem($workflowItems.filter('.highlight').first());
                }
            });

            activateWorkflowItem($workflowItems.filter('.highlight').first());
        });


        // LumisPixel AI features accessible tabs
        $('.lumis-ai-features').each(function(){
            var $section = $(this);

            if ($section.data('aiTabsInitialized')) {
                return;
            }

            $section.data('aiTabsInitialized', true);
            var $tabs = $section.find('[role="tab"]');
            var $panels = $section.find('[role="tabpanel"]');

            function activateFeature($tab, setFocus) {
                var panelId = $tab.attr('aria-controls');

                $tabs.removeClass('active').attr({'aria-selected': 'false', 'tabindex': '-1'});
                $tab.addClass('active').attr({'aria-selected': 'true', 'tabindex': '0'});

                $panels.removeClass('active').attr('hidden', true);
                var $activePanel = $('#' + panelId).addClass('active').removeAttr('hidden');

                var labels = ($activePanel.data('labels') || '').split('|');
                var $thumbLabels = $section.find('.lumis-ai-thumb span');
                var selectedChip = $activePanel.data('chip') || labels[0] || '';

                $section.find('[data-ai-selected-chip]').text(selectedChip);
                $thumbLabels.each(function(index){
                    if (labels[index]) {
                        $(this).text(labels[index]);
                    }
                });

                if (setFocus) {
                    $tab.trigger('focus');
                }
            }

            $tabs.on('click', function(){
                activateFeature($(this), false);
            });

            $tabs.on('keydown', function(event){
                var currentIndex = $tabs.index(this);
                var nextIndex = currentIndex;

                if (event.key === 'ArrowRight' || event.key === 'ArrowDown') {
                    nextIndex = (currentIndex + 1) % $tabs.length;
                } else if (event.key === 'ArrowLeft' || event.key === 'ArrowUp') {
                    nextIndex = (currentIndex - 1 + $tabs.length) % $tabs.length;
                } else if (event.key === 'Home') {
                    nextIndex = 0;
                } else if (event.key === 'End') {
                    nextIndex = $tabs.length - 1;
                } else {
                    return;
                }

                event.preventDefault();
                activateFeature($tabs.eq(nextIndex), true);
            });
        });

        // accordion
        $(".wptb-accordion").on("click",".wptb-item-title", function () {
            $(this).next().slideDown();
            $(".wptb-item--content").not($(this).next()).slideUp();
        });

        $(".wptb-accordion").on("click",".wptb--item", function () {
            $(this).addClass("active").siblings().removeClass("active");
        });


        // Radial Progressbar
        function radial_animate() { 
            $('svg.radial-progress').each(function( index, value ) { 
  
                $(this).find($('circle.bar--animated')).removeAttr( 'style' );    
                // Get element in Veiw port
                var elementTop = $(this).offset().top;
                var elementBottom = elementTop + $(this).outerHeight();
                var viewportTop = $(window).scrollTop();
                var viewportBottom = viewportTop + $(window).height();
                
                if(elementBottom > viewportTop && elementTop < viewportBottom) {
                    var percent = $(value).data('countervalue');
                    var radius = $(this).find($('circle.bar--animated')).attr('r');
                    var circumference = 2 * Math.PI * radius;
                    var strokeDashOffset = circumference - ((percent * circumference) / 100);
                    $(this).find($('circle.bar--animated')).animate({'stroke-dashoffset': strokeDashOffset}, 2800);
                }
            });
        }
        // To check If it is in Viewport 
        var $window = $(window);
        function check_if_in_view() {    
            $('.countervalue').each(function(){
                if ($(this).hasClass('start')){
                    var elementTop = $(this).offset().top;
                    var elementBottom = elementTop + $(this).outerHeight();

                    var viewportTop = $(window).scrollTop();
                    var viewportBottom = viewportTop + $(window).height();

                    if (elementBottom > viewportTop && elementTop < viewportBottom) {
                        $(this).removeClass('start');
                        $('.countervalue').text();
                        var myNumbers = $(this).text();
                        if (myNumbers == Math.floor(myNumbers)) {
                            $(this).animate({
                                Counter: $(this).text()
                            }, {
                                duration: 2800,
                                easing: 'swing',
                                step: function(now) {
                                    $(this).text(Math.ceil(now)  + '%');                                
                                }
                            });
                        } else {
                            $(this).animate({
                                Counter: $(this).text()
                            }, {
                                duration: 2800,
                                easing: 'swing',
                                step: function(now) {                                
                                    $(this).text(now.toFixed(2)  + '$'); 
                                }
                            });
                        }

                        radial_animate();
                    }
                }
            });
        }
        $window.on('scroll', check_if_in_view);


        // Fancybox
        $('[data-fancybox]').fancybox({
			arrows: true,
			animationEffect: [
			//"false",            - disable
			//"fade",
			//"slide",
			//"circular",
			// "tube",
			"zoom-in-out",
			// "rotate"
			],
			transitionEffect: [
			//"false",            - disable
			"fade",
			//"slide",
			// "circular",
			//"tube",
			//"zoom-in-out",
			//"rotate"
			],
			buttons: [
			"zoom",
			//"share",
			//"slideShow",
			"fullScreen",
			//"download",
			//"thumbs",
			"close"
			],
			infobar: false,
		});

        // Youtube
        var $ytvideoTrigger = $(".ytplay-btn");
        $ytvideoTrigger.on("click", function(evt) {  
            $(".ytube-video").addClass("play");
            $("#ytvideo")[0].src += "?autoplay=1";
        });

        // Vertical Accordion
          $('.wptb-country-tab--title').on('click', function () {
            $('.wptb-country-tab--item').removeClass('active');
            $(this).parent('.wptb-country-tab--item').addClass('active');
        });

        // Time Counter
        function makeTimer() {
            var endTime = new Date("14 March 2026");      
            endTime = (Date.parse(endTime) / 1000);
    
            var now = new Date();
            now = (Date.parse(now) / 1000);
    
            var timeLeft = endTime - now;
    
            var days = Math.floor(timeLeft / 86400); 
            var hours = Math.floor((timeLeft - (days * 86400)) / 3600);
            var minutes = Math.floor((timeLeft - (days * 86400) - (hours * 3600 )) / 60);
            var seconds = Math.floor((timeLeft - (days * 86400) - (hours * 3600) - (minutes * 60)));
        
            if (hours < "10") { hours = "0" + hours; }
            if (minutes < "10") { minutes = "0" + minutes; }
            if (seconds < "10") { seconds = "0" + seconds; }
    
            $("#days").html(days);
            $("#hours").html(hours);
            $("#minutes").html(minutes);
            $("#seconds").html(seconds);   
        }
        setInterval(function() { makeTimer(); }, 1000);


        // Shop
        // Product Zoom
        $('.product_zoom_button_group > li > a').eq(0).addClass( "selected" );
        $('.product_zoom_container > .product_zoom_info').eq(0).css('display','block');
        $('.product_zoom_button_group').on("click",function(e){
            if($(e.target).is("a")){

                /*Handle Tab Nav*/
                $('.product_zoom_button_group > li > a').removeClass( "selected");
                $(e.target).addClass( "selected");
                
                /*Handles Tab Content*/
                var clicked_index = $("a",this).index(e.target);
                $('.product_zoom_container > .product_zoom_info').css('display','none');
                $('.product_zoom_container > .product_zoom_info').eq(clicked_index).fadeIn();
            }
            $(this).blur();
            return false;
        });

        // Header Cart open
		$('a.wptb-cart-icon').on('click', function (e) {
			e.preventDefault();
			$('.wptb-cart-box').toggleClass('active');
		});

        // Datepickr / Flatpicker
        $(".flatpickr").flatpickr({
            mode: "range",
            dateFormat: "d-M",
            minDate: "today",
        });
        $(".flatpickr-time").flatpickr({
			enableTime: true,
            noCalendar: true,
            dateFormat: 'h:i K'
		});

        // Nice Select
        $('select').not('.booking-shell select, .hc-premium-shell select').niceSelect();
        

        // Totop Button
        $('.totop a').on('click', function(e) {
            e.preventDefault();
            if (publicShell && reducedMotion.matches) window.scrollTo({top: 0, behavior: 'instant'});
            else $('html, body').animate({scrollTop: 0}, '300');
        });

        // Day-Night Mode Switcher
        var icon = document.getElementById("mode_switcher");

        // if (localStorage.getItem("theme") === "null"){
        //     localStorage.setItem("theme", "light");
        // }

        // let localData = localStorage.getItem("theme");

        // if (localData === "light") {
        //     icon.innerHTML = '<span><i class="bi bi-moon-fill"></i></span>';
        //     document.body.classList.remove("theme-style--light");
        // } else if (localData === "dark"){
        //     icon.innerHTML = '<span><i class="bi bi-sun-fill"></i></span>';
        //     document.body.classList.add("theme-style--light");
        // }

        // icon.onclick = function() {
        //     document.body.classList.toggle("theme-style--light");
        //     if (document.body.classList.contains("theme-style--light")){
        //         icon.innerHTML = '<span><i class="bi bi-sun-fill"></i></span>';
        //         localStorage.setItem("theme", "dark");
        //     } else {
        //         icon.innerHTML = '<span><i class="bi bi-moon-fill"></i></span>';
        //         localStorage.setItem("theme", "light");
        //     }
        // }

        // Lenis Smooth scroll
        // const lenis = new Lenis({
        //     wrapper: window,
        //     content: document.documentElement,
        //     lerp: 0.07,
        //     duration: 1.2,
        //     orientation: 'vertical',
        //     gestureOrientation: 'vertical',
        //     smoothWheel: true,
        //     smoothTouch: false,
        //     wheelMultiplier: 1,
        //     touchMultiplier: 2,
        //     normalizeWheel: true,
        //     easing: (t) => Math.min(1, 1.001 - Math.pow(2, -10 * t)), // https://www.desmos.com/calculator/brs54l4xou
        //     smooth: true,
        // });
        
        // function raf(time) {
        //     lenis.raf(time)
        //     requestAnimationFrame(raf)
        // }
        // requestAnimationFrame(raf);


    });      
})(jQuery);

// Hide header on scroll down
const nav = document.querySelector(".header");
const scrollUp = "top-up";
let lastScroll = 800;

window.addEventListener("scroll", () => {
    const currentScroll = window.pageYOffset;
    if (currentScroll <= 800) {
        if (nav && !nav.hasAttribute("data-lpp-navigation")) nav.classList.remove(scrollUp);
        $('.totop').removeClass('show');
        return;
    }
    
    if (currentScroll > lastScroll) {
        // down
        if (nav && !nav.hasAttribute("data-lpp-navigation")) nav.classList.add(scrollUp);
        $('.totop').addClass('show');
    } else if (currentScroll < lastScroll) {
        // up
        if (nav && !nav.hasAttribute("data-lpp-navigation")) nav.classList.remove(scrollUp);
        $('.totop').removeClass('show');
    }
    lastScroll = currentScroll;
});
