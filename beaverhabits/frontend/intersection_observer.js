
export default {
  template: '<div style="position: absolute"></div>',
  mounted() {
    this.observer = new IntersectionObserver(
      (entries) => {
        if (entries.some((entry) => entry.isIntersecting)) {
          this.$emit("intersection");
        }
      },
      { rootMargin: "100% 0px" },
    );
    this.observer.observe(this.$el);
  },
  beforeUnmount() {
    this.stop();
  },
  methods: {
    stop() {
      if (this.observer) {
        this.observer.disconnect();
        this.observer = null;
      }
    },
  },
};
